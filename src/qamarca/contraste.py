"""Contraste de cada texto sobre o fundo real: o pior 2% dos pixels atrás dele. WCAG AA: 4,5:1, ou 3:1 em texto grande.

A cor do texto é a que aparece: os preenchimentos empilhados (ou o contorno, sem preenchimento), cada parada do
degradê e cada trecho, com o alfa da tinta e a opacidade da camada e dos pais compostos sobre o fundo.
"""
from .cores import lum


def _na_pagina(n, pagina):
    return pagina is None or pagina in (n["pg"], n["z"].split(".")[0])


def textos_da_peca(peca, pagina=None):
    """`pagina`: nome ou índice ("0001", o começo de z; é o que separa páginas de mesmo nome)."""
    return [n for n in peca.camadas if n["ty"] == "TEXT" and n["id"] not in peca.fora and _na_pagina(n, pagina)]


def paginas_com_texto(peca):
    """Índices das páginas com texto."""
    return list(dict.fromkeys(n["z"].split(".")[0] for n in textos_da_peca(peca)))


def _compor(pinturas, fundo):
    """As cores possíveis das pinturas empilhadas sobre o fundo (uma por combinação de paradas)."""
    cores = [fundo]
    for f in pinturas:
        cores = list({tuple(x + (c[k] - x) * c["a"] for x, k in zip(base, "rgb")) for base in cores for c in f["c"]})[:256]
    return cores


def _razao(a, b):
    a, b = lum(*a), lum(*b)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def grupos_de_tinta(t):
    """Trechos com a mesma tinta juntos: (tintas distintas, o grupo de cada trecho)."""
    tintas, de = [], []
    for trecho in t.get("tr") or [t["f"]]:
        if trecho not in tintas:
            tintas.append(trecho)
        de.append(tintas.index(trecho))
    return tintas, de


def medir(peca, imagem, rel, pagina, escala=1, origem=None, mascaras=()):
    """`imagem`: PIL.Image da página, sem os textos, exportada na `escala` dada. `origem`: o ponto da página que caiu
    no canto da imagem (padrão: o canto das camadas de topo). `mascaras[k]`: onde caem as letras do grupo de tinta k
    nos textos de mais de uma tinta (sem máscara, vale a caixa inteira do texto)."""
    textos = textos_da_peca(peca, pagina)
    if not textos:
        return
    provisorio = any(n["n"].upper().startswith("IMAGEM_A_GERAR") and _na_pagina(n, pagina) for n in peca.camadas)
    if origem is None:
        raiz = [n for n in peca.camadas if _na_pagina(n, pagina) and n["z"].count(".") == 1]
        origem = (min(n["x"] for n in raiz), min(n["y"] for n in raiz))
    ox, oy = origem
    camadas = {n["id"]: n for n in peca.camadas}
    im = imagem.convert("RGB")
    for t in textos:
        box = tuple(int(v * escala) for v in (t["x"] - ox, t["y"] - oy, t["x"] - ox + t["w"], t["y"] - oy + t["h"]))
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            continue
        opacidade, no = 1, t
        while no:
            opacidade *= no["o"]
            no = camadas.get(no["pai"])
        if opacidade <= 0:
            rel.aviso("contraste", t["n"], f"{t['n']}: texto invisível (opacidade 0), contraste não medido")
            continue
        meio = (max(1, (box[2] - box[0]) // 2), max(1, (box[3] - box[1]) // 2))
        rec = im.crop(box).resize(meio)
        px = list(getattr(rec, "get_flattened_data", rec.getdata)())
        tintas = grupos_de_tinta(t)[0]
        razoes, fracas = [], []  # `fracas`: inclui a pior parada dos degradês, que só avisa
        for k, trecho in enumerate(tintas):
            atras = px
            if len(tintas) > 1 and k < len(mascaras):
                m = mascaras[k].crop(box).resize(meio)
                atras = [p for p, v in zip(px, getattr(m, "get_flattened_data", m.getdata)()) if v]
                if not atras:  # trecho sem letra visível (espaço, quebra de linha, texto cortado)
                    continue
            atras = sorted(atras, key=lambda p: lum(*p))
            fundos = (atras[int(len(atras) * 0.02)], atras[int(len(atras) * 0.98)])
            pinturas = [f for f in trecho if f["t"] in "sg"]
            foto = next((i for i in range(len(trecho) - 1, -1, -1) if trecho[i]["t"] == "i"), None)
            if foto is not None and not any(f["t"] in "sg" and all(c["a"] >= 0.99 for c in f["c"]) for f in trecho[foto + 1:]):
                rel.aviso("contraste", t["n"], f"{t['n']}: texto preenchido com imagem, contraste não medido (conferir a olho)")
                continue
            if not pinturas and t["s"]:
                pinturas = [{"t": "s", "c": [c]} for c in t["s"]]
            if not pinturas:
                rel.aviso("contraste", t["n"], f"{t['n']}: texto sem preenchimento nem contorno (invisível)")
                continue
            if all(c["a"] == 0 for f in pinturas for c in f["c"]):
                rel.aviso("contraste", t["n"], f"{t['n']}: texto com tinta 100% transparente, contraste não medido")
                continue
            degrade = any(f["t"] == "g" for f in pinturas)
            for fundo in fundos:
                r = [_razao([b + (v - b) * opacidade for b, v in zip(fundo, cor)], fundo) for cor in _compor(pinturas, fundo)]
                razoes.append(max(r) if degrade else min(r))  # degradê só reprova se nem a melhor parada passa
                fracas.append(min(r))
        if not razoes:
            continue
        pior = min(razoes)
        grande = (t.get("fs") or 0) >= 24 or ((t.get("fs") or 0) >= 18.7 and (t.get("fw") or 400) >= 700)
        minimo = 3.0 if grande else 4.5
        if pior >= minimo:
            if min(fracas) < minimo:
                rel.aviso("contraste", t["n"], f"{t['n']}: uma ponta do degradê tem contraste {min(fracas):.1f}:1 (mín {minimo:.1f}:1; conferir a leitura)")
            continue
        if provisorio:
            rel.aviso("contraste", t["n"], f"{t['n']}: contraste {pior:.1f}:1 sobre o IMAGEM_A_GERAR (cinza provisório); medir de novo com a foto")
        else:
            rel.erro("contraste", t["n"], f"{t['n']}: contraste {pior:.1f}:1 sobre o fundo real (mín {minimo:.1f}:1; escurecer a área da foto ou trocar a foto)")
