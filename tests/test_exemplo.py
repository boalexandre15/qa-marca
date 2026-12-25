"""As duas peças de exemplo, de ponta a ponta. Precisa do CLI openpencil."""
import contextlib
import io
import json
import os
import shutil
import sys
import unittest

RAIZ = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(RAIZ, "src"))

from qamarca.cli import main  # noqa: E402


def rodar(peca):
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida):
        rc = main([os.path.join(RAIZ, "exemplo", peca), "--kit", os.path.join(RAIZ, "exemplo", "padaria-aurora"), "--json"])
    return rc, json.loads(saida.getvalue())


@unittest.skipUnless(shutil.which(os.environ.get("QA_MARCA_OPENPENCIL", "openpencil")), "sem o CLI openpencil")
class TestExemplo(unittest.TestCase):
    def test_certa_passa(self):
        rc, rel = rodar("certa.fig")
        self.assertEqual((rc, rel["achados"]), (0, []))

    def test_errada_reprova(self):
        rc, rel = rodar("errada.fig")
        self.assertEqual(rc, 1)
        self.assertEqual(sorted({a["codigo"] for a in rel["achados"]}), ["contraste", "cor", "logo", "margem"])


if __name__ == "__main__":
    unittest.main()
