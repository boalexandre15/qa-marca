import re
import unicodedata

HEX = re.compile(r"#([0-9A-Fa-f]{6})\b")
TOL = 3  # diferença máxima por canal (arredondamento de float)


class QAErro(Exception):
    """A conferência não pôde ser feita (kit ou peça ilegível). Nunca vale como aprovado."""


def hexa(c):
    return "#%02X%02X%02X" % (c["r"], c["g"], c["b"])


def perto(a, b):
    return all(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) <= TOL for i in (1, 3, 5))


def lum(r, g, b):
    def f(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def chave(texto):
    """Nome comparável: sem acento, caixa nem pontuação."""
    plano = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", plano)
