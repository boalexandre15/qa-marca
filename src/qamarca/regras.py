"""As conferências. Entrada: a lista de camadas da peça (ver openpencil.py) e a Marca. Nada aqui lê disco.

Camada: {id, n (nome), ty, z (ordem "0000.0001"), pai, pg (página), mc (componente), kit, x, y, w, h, o, v, fs, fw,
f: [{t: "s"|"g"|"i", c: [{r, g, b, a}]}], s: [contornos], tr: [f de cada trecho], só em texto com cor por trecho}
"""
import os
import re
from dataclasses import asdict, dataclass, field

from .cores import QAErro, hexa, perto

SCRIM_MAX = 0.70  # opacidade máxima de scrim sobre foto
SCRIM_ALT = 0.40  # altura máxima do scrim em relação à lâmina
FORMATOS = {(1080, 1350), (1080, 1920), (1080, 1080), (1200, 628), (1920, 1080), (1080, 566)}
FOTO_NOME = re.compile(r"^(IMG|IMAGEM|FOTO|_?IMG_)", re.I)
# página KIT = biblioteca de componentes da marca: conferida na montagem, fica fora do QA da peça
COMPONENTE = re.compile(r"^(LOGO_|_rotulo|_fundo|TEXTO/|SCRIM/|RODAPE/|MODELO[/_])")


@dataclass
class Opcoes:
    ignorar: tuple = ()           # nomes (começo) de camadas fora das conferências
    layout: bool = True           # aplicar as regras de layout do kit (logo, margens, faixa)
    dica_pagina_kit: str = ""     # complemento da mensagem de peça montada na página KIT
    descartar: tuple = ()         # marcas de versão velha no nome de uma página ou camada de topo (ver descartada)


CORRIGIR = {
    "cor": "Trocar pela cor do kit.",
    "scrim": "Aliviar o degradê e deixá-lo só atrás do texto, em curva suave.",
    "foto": "Fazer a foto cobrir a lâmina e pôr o texto sobre ela.",
    "logo": "Reduzir o logo ou afastá-lo do texto.",
    "margem": "Afastar o elemento da borda.",
    "faixa": "Tirar o bloco sólido e usar scrim em degradê.",
    "contraste": "Escurecer ou clarear a área atrás do texto, ou trocar a foto.",
    "kit": "Montar a peça com os componentes do kit, fora da página KIT.",
    "execucao": "Conferir o arquivo e o kit e rodar de novo.",
}


@dataclass
class Achado:
    nivel: str   # "erro" ou "aviso"
    codigo: str  # cor, scrim, foto, logo, margem, faixa, contraste, kit
    camada: str
    mensagem: str


@dataclass
class Relatorio:
    achados: list = field(default_factory=list)

    def erro(self, codigo, camada, mensagem):
        self.achados.append(Achado("erro", codigo, camada, mensagem))

    def aviso(self, codigo, camada, mensagem):
        self.achados.append(Achado("aviso", codigo, camada, mensagem))

    @property
    def erros(self):
        return [a.mensagem for a in self.achados if a.nivel == "erro"]

    @property
    def avisos(self):
        return [a.mensagem for a in self.achados if a.nivel == "aviso"]

    @property
    def aprovado(self):
        return not self.erros

    def dicionario(self):
        return {"ok": self.aprovado, "achados": [{**asdict(a), "corrigir": CORRIGIR.get(a.codigo, "")} for a in self.achados]}


@dataclass
class Peca:
    """As camadas visíveis, já separadas: as da peça, os logos e o que veio de componente."""
    camadas: list
    na_pagina_kit: list
    tem_kit: bool
    ignoradas: set          # logos e nomes de --ignorar: fora de cor, foto e faixa
    de_componente: set
    logos: set = field(default_factory=set)
    fora: set = field(default_factory=set)      # só o que veio de --ignorar: fora de tudo
    velhas: set = field(default_factory=set)    # versão velha descartada (o contraste esconde antes de exportar)


def descartada(nome, marcas):
    """A marca precisa ser uma palavra no começo ou no fim do nome, ou abrir um parêntese: "FEED_ANTERIOR", "Descartados 2",
    "KIT (DESCARTADA, fora do padrão)"; não "Lixo descartado no lugar certo"."""
    for m in marcas:
        miolo = re.escape(m.strip(" _-").upper())
        if not miolo:
            continue
        palavra = miolo + r"(?:O|A|OS|AS)?" if miolo.endswith("AD") else miolo
        if re.search(rf"(?:^[\W_]*|[(\[]\s*){palavra}(?![^\W\d_])|(?<![^\W_]){palavra}(?:[\W_]*V?\d+)?[\W_]*$", nome.upper()):
            return True
    return False


def preparar(nos, opcoes=Opcoes()):
    velhas, ocultas, containers = set(), set(), set()
    lidos = []
    for n in nos:
        topo = n["pai"] is None or n["pai"] in containers  # página, ou camada direto nela (ou numa seção)
        if n["ty"] in ("CANVAS", "PAGE", "SECTION") or n["z"].count(".") == 0:
            containers.add(n["id"])
        if n["pai"] in velhas or (topo and (descartada(n["n"], opcoes.descartar) or descartada(n["pg"], opcoes.descartar))):
            velhas.add(n["id"])
        elif not n["v"] or n["pai"] in ocultas:
            ocultas.add(n["id"])  # pai oculto oculta os filhos
        else:
            lidos.append(n)
    raiz_kit = {n["z"] for n in lidos if n["pg"] == "KIT" and n["z"].count(".") == 1 and COMPONENTE.match(n["n"])}
    # página "KIT" só é biblioteca quando tem componente do kit; senão é um entregável com esse nome
    biblioteca = bool(raiz_kit) or any(n["pg"] == "KIT" and n.get("kit") for n in lidos)
    no_kit = [n for n in lidos if biblioteca and n["pg"] == "KIT" and n["z"].count(".") == 1 and not COMPONENTE.match(n["n"])]
    camadas = [n for n in lidos if not biblioteca or n["pg"] != "KIT" or (n["z"].count(".") >= 1 and n["z"][:9] not in raiz_kit)]
    pref = tuple(p.upper() for p in opcoes.ignorar)
    nomeada = lambda n, p: bool(p) and (n["n"].upper().startswith(p) or (n.get("mc") or "").upper().startswith(p))
    logos, fora, em_inst = set(), set(), set()
    for n in camadas:
        if nomeada(n, pref) or n["pai"] in fora:
            fora.add(n["id"])
        elif nomeada(n, ("LOGO",)) or n["pai"] in logos:
            logos.add(n["id"])
        if n["ty"] == "INSTANCE" or n.get("kit") or n["pai"] in em_inst:
            em_inst.add(n["id"])
    return Peca(camadas, no_kit, biblioteca, logos | fora, em_inst, logos, fora, velhas)


def area(a, b):
    w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    return max(w, 0) * max(h, 0)


def laminas(camadas):
    """Os frames que são lâmina: os de formato conhecido (sem nenhum, os que não têm frame dentro) e os de 1080 de
    largura mais externos, em qualquer altura. Um frame solto dentro não toma o lugar da lâmina de 1080."""
    frames = [n for n in camadas if n["ty"] == "FRAME"]
    conhecida = [n for n in frames if (round(n["w"]), round(n["h"])) in FORMATOS]
    largas = [n for n in frames if n in conhecida or (round(n["w"]) == 1080 and n["h"] >= 566)]
    dentro = lambda n, de: any(n["z"].startswith(m["z"] + ".") for m in de)
    externas = [n for n in largas if not dentro(n, largas)]
    folhas = [] if conhecida else [n for n in frames if not dentro(n, largas)
                                   and not any(k["pai"] == n["id"] and k["ty"] == "FRAME" for k in camadas)
                                   and not any(m["z"].startswith(n["z"] + ".") for m in largas)]
    escolhidas = {n["z"] for n in conhecida + externas + folhas}
    return [n for n in frames if n["z"] in escolhidas]


def tintas(n):
    """As pinturas visíveis da camada. Em texto com cor por trecho, valem as dos trechos, não a base."""
    return [f for t in n["tr"] for f in t] if n.get("tr") else n["f"]


def cores(peca, marca, rel):
    usadas = {}
    for n in peca.camadas:
        if n["id"] in peca.ignoradas or n["n"].upper().startswith("IMAGEM_A_GERAR"):
            continue
        pinturas = tintas(n)
        for c in [c for f in pinturas if f["t"] in "sg" for c in f["c"]] + n["s"]:
            if c["a"] == 0 and any(f["t"] == "g" for f in pinturas):
                continue
            usadas.setdefault(hexa(c), []).append(n["n"])
    for h, onde in sorted(usadas.items(), key=lambda x: -len(x[1])):
        lugar = ", ".join(sorted(set(onde))[:4])
        if any(perto(h, p) for p in marca.proibidas):
            motivo = marca.proibidas[next(p for p in marca.proibidas if perto(h, p))]
            rel.erro("cor", lugar, f"cor PROIBIDA {h} em {lugar}: {motivo}")
        elif not any(perto(h, p) for p in marca.cores):
            rel.erro("cor", lugar, f"cor fora do kit {h} ({len(onde)}x) em {lugar}")
        else:
            for p, motivo in marca.condicionais.items():
                if perto(h, p):
                    rel.aviso("cor", lugar, f"cor com restrição {h} em {lugar}: {motivo} (o QA não confere o uso; conferir a olho)")


def scrim_e_foto(peca, marca, rel):
    scrim_max = marca.numero("scrim_max_opacity", SCRIM_MAX)
    scrim_alt = marca.numero("scrim_max_height", SCRIM_ALT)
    for fr in laminas(peca.camadas):
        dentro = [n for n in peca.camadas if n["z"].startswith(fr["z"] + ".")]
        fotos = [n for n in dentro if any(f["t"] == "i" for f in n["f"]) and n["id"] not in peca.ignoradas
                 and n["w"] * n["h"] >= 0.15 * fr["w"] * fr["h"]]
        if not fotos:
            continue
        foto_h = max(f["h"] for f in fotos)
        if fr["h"] >= 1900 and foto_h < 0.9 * fr["h"]:
            rel.erro("foto", fr["n"], f"{fr['n']}: story com foto fora da tela cheia ({foto_h / fr['h']:.0%} da altura)")
        z_foto = min(f["z"] for f in fotos)
        for n in dentro:
            if n in fotos or n["id"] in peca.ignoradas or n["ty"] == "TEXT" or not n["f"]:
                continue
            cobre = max(area(n, f) / (f["w"] * f["h"]) for f in fotos)
            lam = n["w"] * n["h"] / (fr["w"] * fr["h"])
            onde = f"{fr['n']}/{n['n']}"
            for f in n["f"]:
                if f["t"] == "s" and f["c"][0]["a"] * n["o"] >= 0.9 and lam >= 0.12:
                    if cobre >= 0.05 and n["z"] > z_foto:
                        rel.erro("faixa", onde, f"{onde}: bloco sólido sobre a foto ({cobre:.0%} da foto)")
                    elif n["z"] < z_foto and cobre < 0.5 and fr["h"] >= 1900:
                        rel.erro("faixa", onde, f"{onde}: bloco sólido de {lam:.0%} da lâmina no lugar da foto")
                if f["t"] == "g" and min(c["a"] for c in f["c"]) * n["o"] >= 0.9 and lam >= 0.12 and n["z"] < z_foto and fr["h"] >= 1900:
                    rel.erro("faixa", onde, f"{onde}: bloco de cor (degradê opaco) de {lam:.0%} da lâmina no lugar da foto")
                if f["t"] == "g" and n["z"] > z_foto and cobre >= 0.05:
                    amax = max(c["a"] for c in f["c"]) * n["o"]
                    if amax > scrim_max:
                        rel.erro("scrim", onde, f"{onde}: scrim pesado, chega a {amax:.0%} (máx {scrim_max:.0%}; véu escuro reprovado)")
                    if n["h"] / fr["h"] > scrim_alt and amax > 0.3:
                        rel.erro("scrim", onde, f"{onde}: scrim cobre {n['h'] / fr['h']:.0%} da altura (máx {scrim_alt:.0%}; só atrás do texto)")
                    if len(f["c"]) < 4:
                        rel.aviso("scrim", onde, f"{onde}: degradê com {len(f['c'])} paradas (borda dura); usar 5 paradas em curva suave")


def layout(peca, marca, rel, arquivo):
    """Logo, margens, foto sangrada e faixa sólida, em lâmina de 1080 de largura. Só o que o kit declara."""
    limite, sozinho, outro = (marca.numero(k) for k in ("logo_max_width", "logo_max_width_alone", "logo_max_width_other"))
    margem_logo, margem_texto = marca.numero("logo_min_margin"), marca.numero("text_min_margin")
    respiro, foto_alt = marca.numero("logo_text_gap"), marca.numero("photo_min_height")
    sem_faixa = "no_solid_band" in marca.regras
    fora = [x.upper() for x in marca.lista("layout_skip")]
    nome_logo = (marca.regras["logo_name"].valor if "logo_name" in marca.regras else "LOGO").upper()
    pulado = lambda t: any(x in t.upper() for x in fora)
    if pulado(os.path.basename(arquivo)):
        return
    sociais = [f for f in laminas(peca.camadas) if round(f["w"]) == 1080 and not pulado(f["n"])]
    for fr in sociais:
        fx, fy, fw, fh = fr["x"], fr["y"], fr["w"], fr["h"]
        dentro = [n for n in peca.camadas if n["z"].startswith(fr["z"] + ".")]
        margem = lambda n: min(n["x"] - fx, fx + fw - n["x"] - n["w"], n["y"] - fy, fy + fh - n["y"] - n["h"])
        logos = [n for n in dentro if n["id"] in peca.logos and n["pai"] not in peca.logos]
        textos = [n for n in dentro if n["ty"] == "TEXT" and n["id"] not in peca.ignoradas and n["w"] > 2]
        fotos = [n for n in dentro if n["id"] not in peca.ignoradas and n["w"] * n["h"] >= 0.15 * fw * fh
                 and (any(f["t"] == "i" for f in n["f"]) or FOTO_NOME.match(n["n"]))]
        for lg in logos:
            onde = f"{fr['n']}/{lg['n']}"
            da_marca = nome_logo in (lg["n"] + " " + (lg.get("mc") or "")).upper()
            check, lim = "logo_max_width", limite
            if not textos and sozinho is not None:
                check, lim = "logo_max_width_alone", sozinho
            elif textos and not da_marca and outro is not None:
                check, lim = "logo_max_width_other", outro
            if lim is not None and lg["w"] / fw > lim + 0.005:
                dica = marca.dica("logo_max_width").replace("{id}", str(lg["id"])) if da_marca else ""
                rel.erro("logo", onde, f"{onde}: logo grande, {lg['w']:.0f} px de largura ({lg['w'] / fw:.0%}; máx {lim:.0%} = {fw * lim:.0f} px)" + dica)
            if margem_logo is not None and margem(lg) < margem_logo - 0.5:
                rel.erro("margem", onde, f"{onde}: logo a {max(margem(lg), 0):.0f} px da borda (mín {margem_logo:.0f} px de respiro)")
            for t in textos if respiro is not None else []:
                if "SCRIPT" in t["n"].upper() or min(t["x"] + t["w"], lg["x"] + lg["w"]) - max(t["x"], lg["x"]) <= 0:
                    continue
                gap = max(lg["y"] - (t["y"] + t["h"]), t["y"] - (lg["y"] + lg["h"]))
                if gap < respiro:
                    rel.erro("logo", onde, f"{onde}: logo colado no texto {t['n']} ({max(gap, 0):.0f} px; mín {respiro:.0f} px)")
        for t in textos if margem_texto is not None else []:
            if margem(t) < margem_texto - 0.5:
                onde = f"{fr['n']}/{t['n']}"
                rel.erro("margem", onde, f"{onde}: texto a {max(margem(t), 0):.0f} px da borda (mín {margem_texto:.0f} px{marca.dica('text_min_margin')})")
        estatico = len([f for f in sociais if f["pg"] == fr["pg"]]) == 1 or re.search(r"ESTATIC|FEED", fr["n"], re.I)
        if foto_alt is not None and fotos and estatico:
            cob = max(f["h"] for f in fotos) / fh
            if cob < foto_alt:
                rel.erro("foto", fr["n"], f"{fr['n']}: foto não sangra ({cob:.0%} da altura; a foto ocupa a lâmina inteira e o texto vai sobre ela, com scrim)")
        for n in dentro if sem_faixa else []:
            if n in fotos or n["id"] in peca.ignoradas or n["ty"] == "TEXT" or not n["f"]:
                continue
            solido = any((f["t"] == "s" and f["c"][0]["a"] * n["o"] >= 0.9) or
                         (f["t"] == "g" and min(c["a"] for c in f["c"]) * n["o"] >= 0.9) for f in n["f"])
            if solido and n["w"] >= 0.95 * fw and 0.03 * fh <= n["h"] <= 0.85 * fh:
                onde = f"{fr['n']}/{n['n']}"
                rel.erro("faixa", onde, f"{onde}: faixa sólida de ponta a ponta ({n['h']:.0f} px de altura) separando a peça" + marca.dica("no_solid_band"))


def conferir(nos, marca, arquivo="", opcoes=Opcoes(), contraste=None):
    """Relatório da peça. `contraste`: função (Peca, Relatorio) que mede o texto sobre a imagem, ou None."""
    peca = preparar(nos, opcoes)
    if not peca.na_pagina_kit and not any(n["ty"] != "CANVAS" for n in peca.camadas):
        raise QAErro("o arquivo não tem peça para conferir (vazio, tudo oculto ou só a biblioteca do kit)")
    rel = Relatorio()
    for n in peca.na_pagina_kit:
        rel.erro("kit", n["n"], f"{n['n']}: peça montada na página KIT; mover para a página PECAS{opcoes.dica_pagina_kit}")
    cores(peca, marca, rel)
    scrim_e_foto(peca, marca, rel)
    if opcoes.layout:
        layout(peca, marca, rel, arquivo)
    if peca.tem_kit:
        soltos = sorted({n["n"] for n in peca.camadas if n["id"] not in peca.de_componente and n["id"] not in peca.fora and (n["ty"] == "TEXT" or n["n"].upper().startswith("LOGO"))})
        if soltos:
            rel.aviso("kit", "", f"fora do kit (não é cópia do KIT): {', '.join(soltos[:6])}; usar a instância do componente")
    if contraste:
        contraste(peca, rel)
    return rel
