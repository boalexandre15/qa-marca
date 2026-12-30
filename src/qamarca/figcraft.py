"""Leitor de .figcraft pelo CLI `figcraft-cli` (QA_MARCA_FIGCRAFT para outro caminho). Lê .fig também.

Mesmo contrato do leitor `openpencil`: `camadas(arquivo)` e `contraste_do_fig(arquivo)`.
"""
import json
import os
import shutil
import subprocess
import tempfile

from .contraste import grupos_de_tinta, medir, paginas_com_texto, textos_da_peca
from .cores import QAErro

TIPO = {"COMPONENT_SET": "COMPONENT_SET", "COMPONENTSET": "COMPONENT_SET"}
GRADIENTE = {"linear": "GRADIENT_LINEAR", "radial": "GRADIENT_RADIAL", "angular": "GRADIENT_ANGULAR",
             "diamond": "GRADIENT_DIAMOND"}


def _cli():
    return os.environ.get("QA_MARCA_FIGCRAFT") or shutil.which("figcraft-cli") or os.path.expanduser("~/bin/figcraft-cli")


def _rodar(args, tempo=600):
    try:
        return subprocess.run([_cli(), *args], capture_output=True, text=True, timeout=tempo)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise QAErro(f"figcraft-cli não rodou: {e}") from None


def comandos(arquivo, lista, gravar=False):
    """Roda `lista` de (comando, parâmetros) no arquivo e devolve os resultados. Com `gravar`, escreve nele mesmo."""
    with tempfile.TemporaryDirectory() as d:
        roteiro = os.path.join(d, "s.json")
        with open(roteiro, "w", encoding="utf-8") as f:
            json.dump([{"command": c, "params": p} for c, p in lista], f)
        extra = ["--out", arquivo, "--in-place"] if gravar else []
        r = _rodar(["run", roteiro, "--in", arquivo, *extra])
    saidas = [json.loads(l) for l in r.stdout.splitlines() if l.startswith("{")]
    ruim = next((s for s in saidas if not s.get("ok")), None)
    if r.returncode or ruim:
        raise QAErro(f"figcraft-cli run falhou: {(ruim or {}).get('error') or (r.stderr or r.stdout)[-400:]}")
    return [s.get("result") for s in saidas]


def paginas(arquivo):
    """Páginas com a árvore resolvida (instâncias abertas, caixas absolutas)."""
    lista = comandos(arquivo, [("page.list", {})])[0]
    nos = comandos(arquivo, [("node.get", {"id": p["id"], "depth": 64}) for p in lista])
    return [dict(n, name=p["name"], id=p["id"]) for p, n in zip(lista, nos)]


def _cor(c, a=1.0):
    if isinstance(c, str):
        h = c.lstrip("#")
        alfa = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return {"r": int(h[0:2], 16), "g": int(h[2:4], 16), "b": int(h[4:6], 16), "a": alfa * a}
    return {"r": round(c["r"] * 255), "g": round(c["g"] * 255), "b": round(c["b"] * 255), "a": c.get("a", 1) * a}


def _tintas(lista):
    saida = []
    for p in lista or []:
        if p.get("visible", True) is False:
            continue
        tipo, op = p.get("type"), p.get("opacity", 1)
        if tipo == "solid":
            saida.append({"t": "s", "c": [_cor(p["color"], op)]})
        elif tipo == "gradient":
            t = {"t": "g", "k": GRADIENTE.get(p.get("kind"), "GRADIENT_LINEAR"),
                 "c": [dict(_cor(s["color"], op), p=s["position"]) for s in p["stops"]]}
            if p.get("from") and p.get("to"):
                (x0, y0), (x1, y1) = p["from"], p["to"]
                dx, dy = x1 - x0, y1 - y0
                q = dx * dx + dy * dy or 1
                # mesma convenção do plugin: a primeira linha leva o ponto da caixa à posição no degradê
                t["m"] = [[dx / q, dy / q, -(x0 * dx + y0 * dy) / q], [-dy / q, dx / q, 0.5 + (x0 * dy - y0 * dx) / q]]
            saida.append(t)
        elif tipo in ("image", "video"):
            saida.append({"t": "i"})
    return saida


def camadas(arquivo):
    pags = paginas(arquivo)
    conjuntos = {}  # id do componente -> nome do conjunto de variantes

    def mapear(n):
        if TIPO.get(n.get("type"), n.get("type")) == "COMPONENT_SET":
            for k in n.get("children", []):
                conjuntos[k["id"]] = n["name"]
        for k in n.get("children", []):
            mapear(k)

    for p in pags:
        mapear(p)
    saida = []

    def andar(n, z, pai, pg, px, py):
        b = n.get("absoluteBounds") or {"x": px + n.get("x", 0), "y": py + n.get("y", 0),
                                        "width": n.get("width", 0), "height": n.get("height", 0)}
        f = _tintas(n.get("fills"))
        tr = None
        if n.get("type") == "TEXT" and n.get("styledRuns"):
            t = [_tintas(x["style"]["fills"]) if x["style"].get("fills") is not None else f for x in n["styledRuns"]]
            fim = max(x["end"] for x in n["styledRuns"])
            inicio = min(x["start"] for x in n["styledRuns"])
            if inicio > 0 or fim < len(n.get("characters", "")):
                t.append(f)
            if any(x != f for x in t):
                tr = t
        mc = None
        if n.get("type") == "INSTANCE":
            mc = conjuntos.get(n.get("mainComponent")) or n.get("mainComponentName") or ""
        saida.append({
            "kit": (n.get("pluginData") or {}).get("kit", ""), "fs": n.get("fontSize"), "fw": n.get("fontWeight"),
            "id": str(n["id"]), "n": n.get("name", ""), "ty": TIPO.get(n.get("type"), n.get("type")), "z": z, "pai": pai,
            "pg": pg, "mc": mc, "x": b["x"], "y": b["y"], "w": b["width"], "h": b["height"],
            "o": n.get("opacity", 1), "v": n.get("visible", True) is not False, "f": f,
            "s": [t["c"][0] for t in _tintas(n.get("strokes")) if t["t"] == "s"], "tr": tr})
        for i, k in enumerate(n.get("children", [])):
            andar(k, f"{z}.{i:04d}", str(n["id"]), pg, b["x"], b["y"])

    for i, p in enumerate(pags):
        saida.append({"kit": "", "fs": None, "fw": None, "id": str(p["id"]), "n": p["name"], "ty": "CANVAS",
                      "z": f"{i:04d}", "pai": None, "pg": p["name"], "mc": None, "x": 0, "y": 0, "w": 0, "h": 0,
                      "o": 1, "v": True, "f": [], "s": [], "tr": None})
        for j, k in enumerate(p.get("children", [])):
            andar(k, f"{i:04d}.{j:04d}", str(p["id"]), p["name"], 0, 0)
    return saida


def _visiveis(n):
    """Caixas do que aparece: oculto não conta, e o que o frame recorta não vaza."""
    if n.get("visible", True) is False:
        return
    if n.get("absoluteBounds"):
        yield n
    if not n.get("clip"):
        for k in n.get("children", []):
            yield from _visiveis(k)


def _render(arq, pagina, escala, png):
    return _rodar(["render", arq, "--page", pagina, "--scale", str(escala), "-o", png])


def _todos(n):
    yield n
    for k in n.get("children", []):
        yield from _todos(k)


def _preparar(copia, velhas, indices):
    """Esconde a versão velha, apaga os textos e crava um marco de 1 px acima e à esquerda do que aparece."""
    pags = paginas(copia)
    lista, origens = [], {}
    for i in indices:
        p = pags[i]
        nos = [n for k in p.get("children", []) for n in _todos(k)]
        sumir = [n["id"] for n in nos if str(n["id"]) in velhas]
        textos = [n["id"] for n in nos if n.get("type") == "TEXT"]
        if sumir:
            lista.append(("node.set", {"ids": sumir, "visible": False}))
        if textos:
            lista.append(("node.set", {"ids": textos, "opacity": 0}))
        vis = [n for k in p.get("children", []) for n in _visiveis(k) if str(n["id"]) not in velhas]
        folga = 400
        for n in vis:
            for e in n.get("effects") or []:
                if e.get("visible", True):
                    off = e.get("offset") or [0, 0]
                    folga = max(folga, 400 + 2 * (e.get("radius", 0) + e.get("spread", 0)) + abs(off[0]) + abs(off[1]))
        x = int(min(n["absoluteBounds"]["x"] for n in vis) // 1 - folga)
        y = int(min(n["absoluteBounds"]["y"] for n in vis) // 1 - folga)
        origens[i] = (x, y)
        lista.append(("page.rename", {"id": p["id"], "name": f"__qa{i}"}))
        lista.append(("node.create", {"type": "rectangle", "parent": p["id"], "name": "__qa_marco", "x": x, "y": y,
                                      "width": 1, "height": 1, "props": {"fill": "#000000"}, "select": False}))
    comandos(copia, lista, gravar=True)
    return origens


def _pintar(copia, textos, grupos, k, tinta):
    """Textos medidos opacos (e os pais também). Com `tinta`, pinta só o grupo `k` dessa cor."""
    pags = paginas(copia)
    lista, abrir = [], set()
    for p in pags:
        caminho = {}

        def andar(n, pais):
            caminho[str(n["id"])] = pais
            for c in n.get("children", []):
                andar(c, pais + [n["id"]])

        for c in p.get("children", []):
            andar(c, [])
        for i, t in textos.items():
            if i not in caminho:
                continue
            abrir.update(caminho[i])
            props = {"ids": [int(i)], "opacity": 1, "strokes": [], "effects": []}
            if tinta:
                cheia = {"type": "solid", "color": tinta}
                props["fills"] = [cheia]
            lista.append(("node.set", props))
            if tinta:
                trechos = t.get("_runs") or [(0, len(t.get("_chars", "")))]
                for j, (ini, fim) in enumerate(trechos):
                    dentro = (grupos[i][j] if j < len(grupos[i]) else 0) == k
                    if fim > ini:
                        lista.append(("text.style", {"id": int(i), "start": ini, "end": fim,
                                                     "textFills": [cheia if dentro else dict(cheia, opacity=0)]}))
    if abrir:
        lista.insert(0, ("node.set", {"ids": sorted(abrir), "opacity": 1}))
    comandos(copia, lista, gravar=True)


def _letras(d, tmp, peca, fundos, trechos):
    """Para cada página de `fundos` {índice: (imagem, escala)}: máscaras, pretos por grupo de tinta e, com degradê,
    a imagem com a tinta real."""
    from PIL import Image, ImageChops
    textos = {t["id"]: dict(t, _runs=trechos.get(t["id"], (None, ""))[0], _chars=trechos.get(t["id"], (None, ""))[1])
              for i in fundos for t in textos_da_peca(peca, i)}
    grupos = {i: grupos_de_tinta(t)[1] for i, t in textos.items()}
    total = max((max(g, default=0) + 1 for g in grupos.values()), default=0)
    degrade = any(f["t"] == "g" for t in textos.values() for trecho in grupos_de_tinta(t)[0] for f in trecho)

    def variante(k, tinta):
        copia = os.path.join(d, "m.figcraft")
        shutil.copy2(tmp, copia)
        _pintar(copia, textos, grupos, k, tinta)
        imagens = {}
        for i, (fundo, escala) in fundos.items():
            png = os.path.join(d, "m.png")
            r = _render(copia, f"__qa{int(i)}", escala, png)
            if r.returncode or not os.path.exists(png):
                raise QAErro(f"contraste não medido: máscara das letras falhou: {(r.stderr or r.stdout)[-300:]}")
            imagens[i] = Image.open(png).convert("RGB").crop((0, 0, *fundo.size))
            os.remove(png)
        return imagens

    saida = {i: {"mascaras": [], "pretos": [], "pintado": None} for i in fundos}
    for k in range(total):
        preto, branco = variante(k, "#000000"), variante(k, "#FFFFFF")
        for i in fundos:
            r_, g_, b_ = ImageChops.difference(branco[i], preto[i]).split()
            saida[i]["mascaras"].append(ImageChops.lighter(ImageChops.lighter(r_, g_), b_))
            saida[i]["pretos"].append(preto[i])
    if degrade:
        for i, imagem in variante(0, None).items():
            saida[i]["pintado"] = imagem
    return saida


def _trechos(arquivo):
    """{id do texto: (intervalos na ordem de `tr`, caracteres)}."""
    saida = {}
    for p in paginas(arquivo):
        for n in _todos(p):
            if n.get("type") != "TEXT":
                continue
            chars = n.get("characters", "")
            runs = [(x["start"], x["end"]) for x in n.get("styledRuns") or []]
            if runs:
                if min(a for a, _ in runs) > 0:
                    runs.append((0, min(a for a, _ in runs)))
                elif max(b for _, b in runs) < len(chars):
                    runs.append((max(b for _, b in runs), len(chars)))
            saida[str(n["id"])] = (runs or None, chars)
    return saida


def contraste_do_fig(arquivo):
    """Renderiza cada página com texto, sem os textos (numa cópia), e mede o contraste. Não mediu = QAErro."""
    def passo(peca, rel):
        pags = paginas_com_texto(peca)
        if not pags:
            return
        try:
            from PIL import Image
        except ImportError:
            raise QAErro("contraste não medido: falta o Pillow (pip install pillow)") from None
        Image.MAX_IMAGE_PIXELS = None
        with tempfile.TemporaryDirectory() as d:
            tmp = os.path.join(d, "f.figcraft")
            r = _rodar(["convert", arquivo, tmp])
            if r.returncode:
                raise QAErro(f"contraste não medido: conversão falhou: {(r.stderr or r.stdout)[-300:]}")
            trechos = _trechos(tmp)
            origens = _preparar(tmp, peca.velhas, [int(p) for p in pags])
            fundos = {}
            for n_, indice in enumerate(pags):
                png = os.path.join(d, f"{n_}.png")
                escala = 1.0
                r = _render(tmp, f"__qa{int(indice)}", escala, png)
                while r.returncode and escala > 0.06:  # apresentação grande: o fundo se mede igual numa imagem menor
                    escala = round(escala / 2, 3)
                    r = _render(tmp, f"__qa{int(indice)}", escala, png)
                if r.returncode or not os.path.exists(png):
                    raise QAErro(f"contraste não medido: render da página falhou: {(r.stderr or r.stdout)[-300:]}")
                fundos[indice] = (Image.open(png).convert("RGB"), escala)
            letras = _letras(d, tmp, peca, fundos, trechos)
            for indice, (fundo, escala) in fundos.items():
                medir(peca, fundo, rel, indice, escala, origens[int(indice)], **letras[indice])
    return passo
