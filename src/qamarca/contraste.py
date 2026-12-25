"""Contraste de cada texto sobre o fundo real: o pior 2% dos pixels atrás dele. WCAG AA: 4,5:1, ou 3:1 em texto grande."""
from .cores import lum


def textos_da_peca(peca, pagina=None):
    return [n for n in peca.camadas if n["ty"] == "TEXT" and pagina in (None, n["pg"]) and n["f"] and n["f"][0]["t"] == "s"]


def paginas_com_texto(peca):
    return list(dict.fromkeys(n["pg"] for n in textos_da_peca(peca)))


def medir(peca, imagem, rel, pagina, escala=1):
    """`imagem`: PIL.Image da página, sem os textos, exportada na `escala` dada."""
    textos = textos_da_peca(peca, pagina)
    if not textos:
        return
    provisorio = any(n["n"].upper().startswith("IMAGEM_A_GERAR") and n["pg"] == pagina for n in peca.camadas)
    raiz = [n for n in peca.camadas if n["pg"] == pagina and n["z"].count(".") == 1]
    ox, oy = min(n["x"] for n in raiz), min(n["y"] for n in raiz)
    im = imagem.convert("RGB")
    for t in textos:
        box = tuple(int(v * escala) for v in (t["x"] - ox, t["y"] - oy, t["x"] - ox + t["w"], t["y"] - oy + t["h"]))
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            continue
        rec = im.crop(box).resize((max(1, (box[2] - box[0]) // 2), max(1, (box[3] - box[1]) // 2)))
        px = sorted(lum(*p) for p in getattr(rec, "get_flattened_data", rec.getdata)())
        fundos = (px[int(len(px) * 0.02)], px[int(len(px) * 0.98)])
        c = t["f"][0]["c"][0]
        lt = lum(c["r"], c["g"], c["b"])
        pior = min((max(lt, b) + 0.05) / (min(lt, b) + 0.05) for b in fundos)
        grande = (t.get("fs") or 0) >= 24 or ((t.get("fs") or 0) >= 18.7 and (t.get("fw") or 400) >= 700)
        minimo = 3.0 if grande else 4.5
        if pior >= minimo:
            continue
        if provisorio:
            rel.aviso("contraste", t["n"], f"{t['n']}: contraste {pior:.1f}:1 sobre o IMAGEM_A_GERAR (cinza provisório); medir de novo com a foto")
        else:
            rel.erro("contraste", t["n"], f"{t['n']}: contraste {pior:.1f}:1 sobre o fundo real (mín {minimo:.1f}:1; escurecer a área da foto ou trocar a foto)")
