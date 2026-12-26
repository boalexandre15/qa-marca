"""Contraste de cada texto sobre o fundo real: o pior 2% dos pixels atrás dele. WCAG AA: 4,5:1, ou 3:1 em texto grande.

A cor do texto é a que aparece: os preenchimentos empilhados (ou o contorno, sem preenchimento), cada parada do
degradê e cada trecho, com o alfa da tinta e a opacidade da camada e dos pais compostos sobre o fundo.
"""
from .cores import lum
from .regras import area

FOLGA = 2  # px em volta das letras onde o fundo também conta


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


def _pixels(imagem):
    return list(getattr(imagem, "get_flattened_data", imagem.getdata)())


def _letras(mascara, box):
    """Onde caem as letras dentro da caixa, com a folga em volta."""
    from PIL import ImageFilter
    largo = mascara.crop((box[0] - FOLGA, box[1] - FOLGA, box[2] + FOLGA, box[3] + FOLGA))
    largo = largo.point(lambda v: 255 if v > 24 else 0).filter(ImageFilter.MaxFilter(2 * FOLGA + 1))
    return largo.crop((FOLGA, FOLGA, largo.width - FOLGA, largo.height - FOLGA))


def _fracao_ilegivel(box, cobertura, preto, pintado, fundo, opacidade, minimo):
    """Fração do miolo das letras abaixo do mínimo, com a cor que o degradê pinta em cada ponto.
    `pintado - preto`, dividido pela cobertura, devolve a tinta mesmo na borda suavizada."""
    cob = _pixels(cobertura.crop(box))
    teto = max(cob)
    ruins = total = 0
    for c, p, q, f in zip(cob, _pixels(preto.crop(box)), _pixels(pintado.crop(box)), _pixels(fundo.crop(box))):
        if c <= 24 or c < 0.6 * teto:
            continue
        cor = [b + (min(255, max(0, (y - x) * 255 / c)) - b) * opacidade for x, y, b in zip(p, q, f)]
        total += 1
        ruins += _razao(cor, f) < minimo
    return ruins / total if total else 0


def medir(peca, imagem, rel, pagina, escala=1, origem=None, mascaras=None, pretos=(), pintado=None):
    """`imagem`: PIL.Image da página, sem os textos, exportada na `escala` dada. `origem`: o ponto da página que caiu
    no canto da imagem (padrão: o canto das camadas de topo). `mascaras[k]`: a cobertura (imagem "L") das letras do
    grupo de tinta k; sem máscaras, vale a caixa inteira do texto. `pintado` (os textos com a tinta real) e `pretos[k]`
    (o grupo k em preto) servem para medir o degradê onde cada pixel cai."""
    textos = textos_da_peca(peca, pagina)
    if not textos:
        return
    provisorios = [n for n in peca.camadas if n["n"].upper().startswith("IMAGEM_A_GERAR") and _na_pagina(n, pagina)]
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
        px = _pixels(im.crop(box).resize(meio))
        tintas = grupos_de_tinta(t)[0]
        areas = []  # por tinta, os pixels do fundo atrás das letras dela; vazio = a caixa inteira
        if mascaras is not None:
            for k in range(len(tintas)):
                letras = _letras(mascaras[k], box).resize(meio) if k < len(mascaras) else None
                areas.append([p for p, v in zip(px, _pixels(letras)) if v] if letras else [])
            if not any(areas):
                rel.aviso("contraste", t["n"], f"{t['n']}: letras não localizadas (cobertas ou cortadas), contraste medido na caixa inteira (conferir a olho)")
                areas = []
        grande = (t.get("fs") or 0) >= 24 or ((t.get("fs") or 0) >= 18.7 and (t.get("fw") or 400) >= 700)
        minimo = 3.0 if grande else 4.5
        razoes, fracas, ilegivel = [], [], 0  # `fracas`: inclui a pior parada dos degradês
        for k, trecho in enumerate(tintas):
            atras = areas[k] if areas else px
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
                razoes.append(max(r) if degrade else min(r))  # sem os pixels, degradê só reprova se nem a melhor parada passa
                fracas.append(min(r))
            if degrade and areas and pintado is not None:
                ilegivel = max(ilegivel, _fracao_ilegivel(box, mascaras[k], pretos[k], pintado, im, opacidade, minimo))
        if not razoes:
            continue
        pior = min(razoes)
        if pior >= minimo and ilegivel <= 0.5:
            if ilegivel > 0.05 or min(fracas) < minimo:
                quanto = f" ({ilegivel:.0%} das letras)" if ilegivel > 0.05 else ""
                rel.aviso("contraste", t["n"], f"{t['n']}: uma ponta do degradê tem contraste {min(fracas):.1f}:1{quanto} (mín {minimo:.1f}:1; conferir a leitura)")
            continue
        medida = f"contraste {pior:.1f}:1" if pior < minimo else f"degradê com {ilegivel:.0%} das letras abaixo do mínimo,"
        if any(area(t, p) > 0 for p in provisorios):
            rel.aviso("contraste", t["n"], f"{t['n']}: {medida} sobre o IMAGEM_A_GERAR (cinza provisório); medir de novo com a foto")
        else:
            rel.erro("contraste", t["n"], f"{t['n']}: {medida} sobre o fundo real (mín {minimo:.1f}:1; escurecer a área da foto ou trocar a foto)")
