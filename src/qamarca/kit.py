"""Lê o kit (formato Sotaque: brand.yaml) e tira dele a paleta e as regras de conferência.

Regra de marca é uma restrição do kit com "check" (e, se preciso, "value" e "hint"):

    restrictions:
    - {id: qa-logo, name: Logo até 24% da largura, check: logo_max_width, value: "0.24"}
"""
import difflib
import math
import os
import re
import zipfile
from dataclasses import dataclass, field

from .cores import HEX, QAErro, chave

CHECKS = {
    "logo_max_width": "logo da marca: fração máxima da largura da lâmina",
    "logo_max_width_alone": "o mesmo, em lâmina sem texto (padrão: logo_max_width)",
    "logo_max_width_other": "outros logos, como o de produto (padrão: logo_max_width)",
    "logo_name": "trecho do nome da camada que identifica o logo da marca (padrão: LOGO)",
    "logo_min_margin": "distância mínima do logo à borda, em px",
    "text_min_margin": "distância mínima do texto à borda, em px",
    "logo_text_gap": "respiro mínimo entre logo e texto, em px",
    "photo_min_height": "peça estática: fração mínima da altura coberta pela foto",
    "no_solid_band": "proíbe faixa sólida de ponta a ponta",
    "scrim_max_opacity": "opacidade máxima do scrim (padrão 0.70)",
    "scrim_max_height": "altura máxima do scrim em relação à lâmina (padrão 0.40)",
    "layout_skip": "nomes de arquivo ou lâmina que ficam fora das regras de layout, separados por vírgula",
    "shared_colors": "ids de cores que as submarcas herdam, separados por vírgula",
}


FRACOES = {"logo_max_width", "logo_max_width_alone", "logo_max_width_other", "photo_min_height", "scrim_max_opacity", "scrim_max_height"}
PIXELS = {"logo_min_margin", "text_min_margin", "logo_text_gap"}
COM_TEXTO = {"logo_name", "layout_skip", "shared_colors"}
CHAVES_DA_REGRA = ("check", "value", "hint")


@dataclass(frozen=True)
class Regra:
    check: str
    valor: str = ""
    dica: str = ""


@dataclass
class Marca:
    id: str
    cores: dict = field(default_factory=dict)      # HEX -> descrição
    proibidas: dict = field(default_factory=dict)  # HEX -> motivo
    regras: dict = field(default_factory=dict)     # check -> Regra
    herdadas: list = field(default_factory=list)   # HEX que as submarcas herdam

    def numero(self, check, padrao=None):
        r = self.regras.get(check)
        if not r:
            return padrao
        try:
            return float(str(r.valor).replace(",", "."))
        except ValueError:
            raise QAErro(f"kit {self.id}: a regra '{check}' precisa de um número em value, veio '{r.valor}'") from None

    def lista(self, check):
        r = self.regras.get(check)
        return [x.strip() for x in str(r.valor).split(",") if x.strip()] if r else []

    def dica(self, check):
        r = self.regras.get(check)
        return r.dica if r else ""


def _lista_de_dicts(kit, campo, id_marca):
    v = kit.get(campo) or []
    if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
        raise QAErro(f"kit {id_marca}: '{campo}' precisa ser uma lista de itens")
    return v


def _texto(item, campo, id_marca):
    v = item.get(campo, "")
    if v is None:
        return ""
    if not isinstance(v, (str, int, float)):
        raise QAErro(f"kit {id_marca}: '{campo}' de '{_rotulo(item)}' precisa ser um texto")
    return str(v)


def _rotulo(item):
    v = item.get("id")
    return v if isinstance(v, str) else "?"


def _regra(r, id_marca):
    """A regra conferida já na leitura: valor errado ou chave digitada errada nunca desliga a conferência em silêncio."""
    onde = f"kit {id_marca}: a regra '{_rotulo(r)}'"
    for k in r:
        baixa = str(k).lower()
        if k not in CHAVES_DA_REGRA and (difflib.get_close_matches(baixa, CHAVES_DA_REGRA, 1, 0.75) or baixa in ("valor", "dica", "cheque")):
            raise QAErro(f"{onde} tem a chave '{k}'; o certo é check, value ou hint")
    if "check" not in r:
        if "value" in r and _texto(r, "value", id_marca):
            raise QAErro(f"{onde} tem value sem check")
        return None
    check = _texto(r, "check", id_marca)
    if check not in CHECKS:
        raise QAErro(f"{onde} usa check '{check}', que não existe")
    valor = _texto(r, "value", id_marca).strip()
    if check in FRACOES | PIXELS:
        try:
            n = float(valor.replace(",", "."))
        except ValueError:
            raise QAErro(f"{onde} ({check}) precisa de um número em value, veio '{valor}'") from None
        if not math.isfinite(n) or n < 0 or (check in FRACOES and n > 1):
            faixa = "uma fração de 0 a 1 (24% = 0.24)" if check in FRACOES else "um número de pixels, zero ou mais"
            raise QAErro(f"{onde} ({check}) precisa de {faixa}, veio '{valor}'")
    elif check in COM_TEXTO and not valor:
        raise QAErro(f"{onde} ({check}) precisa de value")
    return Regra(check, valor, _texto(r, "hint", id_marca))


def marca_do_kit(kit, id_marca=""):
    """Paleta, cores proibidas e regras de um kit já carregado (dict)."""
    id_marca = kit["id"] if isinstance(kit.get("id"), str) and kit["id"] else id_marca
    lista = _lista_de_dicts(kit, "colors", id_marca)
    cores = {}
    for c in lista:
        h = _texto(c, "hex", id_marca)
        if not h:
            continue
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", h):
            raise QAErro(f"kit {id_marca}: a cor '{_rotulo(c)}' tem hex inválido '{h[:20]}' (use #RRGGBB)")
        cores[h.upper()] = f"{_texto(c, 'name', id_marca) or _texto(c, 'id', id_marca)}. {_texto(c, 'usage', id_marca)}"[:90]
    proib, regras = {}, {}
    for r in _lista_de_dicts(kit, "restrictions", id_marca):
        nome = _texto(r, "name", id_marca)
        regra = _regra(r, id_marca)
        if regra:
            if regra.check in regras:
                raise QAErro(f"kit {id_marca}: o check '{regra.check}' aparece em duas restrições")
            regras[regra.check] = regra
        # HEX citado no nome da restrição é proibido se está fora da paleta ou se a regra diz "fora do logo"
        for m in HEX.finditer(nome):
            h = "#" + m.group(1).upper()
            if h not in cores or "fora do logo" in nome.lower():
                proib[h] = nome[:120]
    for h in proib:
        cores.pop(h, None)
    herda = {x.strip() for x in regras["shared_colors"].valor.split(",")} if "shared_colors" in regras else set()
    herdadas = [c["hex"].upper() for c in lista if c.get("id") in herda and c.get("hex")]
    return Marca(id_marca, cores, proib, regras, herdadas)


def carregar(caminho):
    """Kit em dict a partir da pasta da marca, do brand.yaml ou do zip exportado."""
    import yaml

    try:
        if zipfile.is_zipfile(caminho):
            with zipfile.ZipFile(caminho) as z:
                nomes = [n for n in z.namelist() if n.rsplit("/", 1)[-1] == "brand.yaml" and n.count("/") <= 1]
                if not nomes:
                    raise QAErro(f"{caminho}: o zip não tem brand.yaml")
                if z.getinfo(nomes[0]).file_size > 1_000_000:
                    raise QAErro(f"{caminho}: brand.yaml grande demais")
                texto = z.read(nomes[0]).decode("utf-8")
            padrao = os.path.splitext(os.path.basename(caminho))[0]
        else:
            arq = os.path.join(caminho, "brand.yaml") if os.path.isdir(caminho) else caminho
            with open(arq, encoding="utf-8") as f:
                texto = f.read(1_000_001)
            if len(texto) > 1_000_000:
                raise QAErro(f"{caminho}: brand.yaml grande demais")
            padrao = os.path.basename(os.path.dirname(os.path.abspath(arq)))
        kit = yaml.load(texto, yaml.BaseLoader)
    except QAErro:
        raise
    except Exception as e:
        raise QAErro(f"kit não abre: {str(e)[:200] or type(e).__name__}") from None
    if not isinstance(kit, dict):
        raise QAErro(f"{caminho}: não é um kit de marca")
    kit.setdefault("id", padrao)
    return kit


def submarcas(dados, marca):
    """Pastas de submarca (marca-nome) dentro da pasta de kits."""
    return sorted(d for d in os.listdir(dados) if d.startswith(marca + "-"))


def submarca(dados, marca, nome):
    """A submarca que corresponde ao nome dado, ou None."""
    alvo = chave(nome.replace("+", " mais"))
    if alvo.startswith(chave(marca)) and alvo != chave(marca):  # "Marca Empresas" = submarca "empresas"
        alvo = alvo[len(chave(marca)):]
    if os.path.isdir(os.path.join(dados, f"{marca}-{alvo}")):
        return f"{marca}-{alvo}"
    achadas = [d for d in submarcas(dados, marca) if alvo and alvo in chave(d[len(marca) + 1:])]
    return achadas[0] if len(achadas) == 1 else None


def submarcas_no_caminho(dados, marca, caminho):
    """Submarcas cujo nome aparece no caminho da peça."""
    so = chave(caminho)
    return [d for d in submarcas(dados, marca) if d[len(marca) + 1:].replace("-", "") in so]


def com_submarca(mae, filha):
    """Cores da submarca mais as que ela herda da marca-mãe (branco e shared_colors). Regras seguem as da mãe."""
    herdadas = {"#FFFFFF"} | set(mae.herdadas)
    neutros = {h: f for h, f in mae.cores.items() if h in herdadas}
    return Marca(filha.id, {**neutros, **filha.cores}, {**mae.proibidas, **filha.proibidas}, {**mae.regras, **filha.regras}, mae.herdadas)
