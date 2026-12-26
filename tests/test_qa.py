"""Só a marca fictícia "Padaria Aurora"."""
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from qamarca import Opcoes, QAErro, carregar, conferir, marca_do_kit, openpencil  # noqa: E402
from qamarca.contraste import medir  # noqa: E402
from qamarca.kit import com_submarca, submarca  # noqa: E402

KIT = {
    "id": "padaria-aurora",
    "colors": [{"id": "trigo", "name": "Trigo", "hex": "#F2C14E"}, {"id": "forno", "name": "Forno", "hex": "#3B1F12"},
               {"id": "farinha", "name": "Farinha", "hex": "#FBF7EF"}],
    "restrictions": [
        {"id": "neon", "name": "Não usar o rosa #FF00AA"},
        {"id": "a", "name": "logo", "check": "logo_max_width", "value": "0.25", "hint": ". Reduzir {id}"},
        {"id": "b", "name": "margem", "check": "logo_min_margin", "value": "60"},
        {"id": "c", "name": "texto", "check": "text_min_margin", "value": "32"},
        {"id": "d", "name": "respiro", "check": "logo_text_gap", "value": "32"},
        {"id": "e", "name": "foto", "check": "photo_min_height", "value": "0.85"},
        {"id": "f", "name": "faixa", "check": "no_solid_band"},
        {"id": "g", "name": "herda", "check": "shared_colors", "value": "farinha"},
    ],
}


ORIGENS = '{"0": [0, 0], "1": [0, 0]}'


def cor(h, a=1):
    return {"r": int(h[1:3], 16), "g": int(h[3:5], 16), "b": int(h[5:7], 16), "a": a}


def no(z, nome, ty="RECTANGLE", x=0, y=0, w=1080, h=1350, f=(), pg="PECAS", **k):
    pai = z.rsplit(".", 1)[0] if z.count(".") > 1 else None
    return {"id": z, "n": nome, "ty": ty, "z": z, "pai": pai, "pg": pg, "mc": None, "kit": "", "x": x, "y": y, "w": w, "h": h,
            "o": 1, "v": True, "fs": k.get("fs"), "fw": 400, "f": list(f), "s": []}


def solido(h, a=1):
    return {"t": "s", "c": [cor(h, a)]}


def peca(*extra):
    return [no("0000", "PECAS", "CANVAS", w=0, h=0), no("0000.0000", "FEED", "FRAME", f=[solido("#3B1F12")]),
            no("0000.0000.0000", "FOTO", f=[{"t": "i"}]), *extra]


def codigos(rel):
    return sorted(a.codigo for a in rel.achados if a.nivel == "erro")


class TestQA(unittest.TestCase):
    def setUp(self):
        self.marca = marca_do_kit(KIT)

    def test_peca_certa_passa(self):
        r = conferir(peca(no("0000.0000.0001", "TITULO", "TEXT", 80, 100, 600, 80, [solido("#FBF7EF")]),
                          no("0000.0000.0002", "LOGO", "FRAME", 80, 1200, 200, 60)), self.marca)
        self.assertTrue(r.aprovado, r.erros)

    def test_cores(self):
        r = conferir(peca(no("0000.0000.0001", "A", w=10, h=10, f=[solido("#00FF00")]),
                          no("0000.0000.0002", "B", w=10, h=10, f=[solido("#FF00AA")])), self.marca)
        self.assertEqual(codigos(r), ["cor", "cor"])
        self.assertIn("PROIBIDA", " ".join(r.erros))

    def test_logo_margem_e_respiro(self):
        r = conferir(peca(no("0000.0000.0001", "TITULO", "TEXT", 20, 1150, 600, 80, [solido("#FBF7EF")]),
                          no("0000.0000.0002", "LOGO", "FRAME", 20, 1240, 400, 60)), self.marca)
        self.assertEqual(codigos(r), ["logo", "logo", "margem", "margem"])
        self.assertIn("Reduzir 0000.0000.0002", " ".join(r.erros))

    def test_scrim_e_faixa(self):
        degrade = {"t": "g", "c": [cor("#3B1F12", 0), cor("#3B1F12", 0.9)]}
        r = conferir(peca(no("0000.0000.0001", "SCRIM", y=350, h=1000, f=[degrade]),
                          no("0000.0000.0002", "FAIXA", y=1200, h=150, f=[solido("#F2C14E")])), self.marca)
        self.assertIn("scrim", codigos(r))
        self.assertIn("faixa", codigos(r))
        self.assertTrue(r.avisos)

    def test_foto_que_nao_sangra(self):
        nos = peca()
        nos[2]["h"] = 700
        self.assertEqual(codigos(conferir(nos, self.marca)), ["foto"])

    def test_sem_regra_nao_cobra_layout(self):
        marca = marca_do_kit({**KIT, "restrictions": []})
        r = conferir(peca(no("0000.0000.0001", "LOGO", "FRAME", 0, 0, 900, 60)), marca)
        self.assertTrue(r.aprovado, r.erros)

    def test_layout_desligado(self):
        nos = peca(no("0000.0000.0001", "LOGO", "FRAME", 0, 0, 900, 60))
        self.assertTrue(conferir(nos, self.marca, opcoes=Opcoes(layout=False)).aprovado)

    def test_regra_desconhecida_nao_passa_calada(self):
        with self.assertRaises(QAErro):
            marca_do_kit({**KIT, "restrictions": [{"id": "x", "name": "x", "check": "nada"}]})

    def test_submarca_herda_neutro(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "padaria-aurora-cafe"))
            self.assertEqual(submarca(d, "padaria-aurora", "Café"), "padaria-aurora-cafe")
        filha = marca_do_kit({"id": "padaria-aurora-cafe", "colors": [{"id": "grao", "hex": "#6F4E37"}]})
        self.assertEqual(sorted(com_submarca(self.marca, filha).cores), ["#6F4E37", "#FBF7EF"])

    def test_carregar_pasta_e_zip(self):
        texto = "sotaque: 1\nbrand: {name: Padaria Aurora}\ncolors:\n- {id: trigo, hex: '#F2C14E'}\n"
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "aurora"))
            with open(os.path.join(d, "aurora", "brand.yaml"), "w") as f:
                f.write(texto)
            z = os.path.join(d, "aurora.zip")
            with zipfile.ZipFile(z, "w") as zz:
                zz.writestr("brand.yaml", texto)
            for origem in (os.path.join(d, "aurora"), z):
                self.assertEqual(list(marca_do_kit(carregar(origem)).cores), ["#F2C14E"])

    def test_contraste(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("sem Pillow")
        from qamarca.regras import Relatorio, preparar
        nos = peca(no("0000.0000.0001", "CLARO", "TEXT", 80, 100, 400, 60, [solido("#FBF7EF")], fs=40))
        for fundo, erros in (("#FFFFFF", 1), ("#3B1F12", 0)):
            rel = Relatorio()
            medir(preparar(nos), Image.new("RGB", (1080, 1350), fundo), rel, "PECAS")
            self.assertEqual(len(rel.erros), erros)

    def test_arquivo_sem_peca_nao_passa(self):
        for nos in ([], [no("0000", "PECAS", "CANVAS", w=0, h=0)], [dict(n, v=False) for n in peca()],
                    [no("0000", "KIT", "CANVAS", pg="KIT"), no("0000.0000", "LOGO_A", "COMPONENT", pg="KIT")]):
            with self.assertRaises(QAErro):
                conferir(nos, self.marca)

    def test_pagina_chamada_kit_sem_componente_e_entregavel(self):
        nos = [dict(n, pg="KIT") for n in peca()]
        self.assertTrue(conferir(nos, self.marca).aprovado)
        nos.append(no("0000.0001", "LOGO_A", "COMPONENT", pg="KIT"))
        self.assertIn("kit", codigos(conferir(nos, self.marca)))

    def test_versao_descartada_fica_fora(self):
        nos = peca()
        nos += [no("0000.0001", "FEED_ANTERIOR", "FRAME", x=-1200, f=[solido("#00FF00")]),
                no("0000.0001.0000", "B", x=-1200, w=10, h=10, f=[solido("#00FF00")])]
        self.assertIn("cor", codigos(conferir(nos, self.marca)))
        self.assertTrue(conferir(nos, self.marca, opcoes=Opcoes(descartar=("_anterior",))).aprovado)

    def test_valor_errado_nao_desliga_a_regra(self):
        ruins = [{"check": "logo_max_width", "value": v} for v in ("24", "nan", "inf", "-1", "", "muito")]
        ruins += [{"Check": "no_solid_band"}, {"chek": "no_solid_band"}, {"check": ""}, {"valor": "0.2"}, {"value": "0.2"},
                  {"check": "logo_min_margin", "value": "-2"}, {"check": "layout_skip"}]
        for r in ruins:
            with self.assertRaises(QAErro, msg=r):
                marca_do_kit({**KIT, "restrictions": [{"id": "x", "name": "x", **r}]})
        with self.assertRaises(QAErro):
            marca_do_kit({**KIT, "restrictions": [{"check": "no_solid_band"}, {"check": "no_solid_band"}]})

    def test_kit_malformado_vira_qaerro(self):
        for kit in ({"colors": "abc"}, {"colors": [{"hex": "#12"}]}, {"restrictions": [{"name": ["x"]}]}, {"restrictions": {"a": 1}}):
            with self.assertRaises(QAErro, msg=kit):
                marca_do_kit(kit)
        bomba = ["x"]
        for _ in range(12):
            bomba = [bomba] * 10
        for kit in ({"id": bomba, "colors": [{"id": bomba, "hex": "#12"}]}, {"restrictions": [{"id": bomba, "name": bomba}]}):
            with self.assertRaises(QAErro):
                marca_do_kit(kit)
        with tempfile.TemporaryDirectory() as d:
            for texto in ("[" * 5000, "colors: [\n"):
                arq = os.path.join(d, "brand.yaml")
                with open(arq, "w") as f:
                    f.write(texto)
                with self.assertRaises(QAErro, msg=texto[:20]):
                    carregar(arq)

    def test_pagina_grande_demais_e_medida_em_escala_menor(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("sem Pillow")
        nos = peca(no("0000.0000.0001", "OK", "TEXT", 80, 100, 400, 60, [solido("#FBF7EF")], fs=40))

        def rodar(args, tempo):
            if args[0] == "export":
                escala = float(args[args.index("--scale") + 1])
                if escala == 1:
                    return subprocess.CompletedProcess(args, 1, "", "An image can hold at most 364500 pixels; this one would be 1080 by 1350")
                Image.new("RGB", (int(1080 * escala), int(1350 * escala)), "#FFFFFF").save(args[-1])
            return subprocess.CompletedProcess(args, 0, ORIGENS if args[0] == "eval" else "", "")

        with tempfile.NamedTemporaryFile(suffix=".fig") as fig, mock.patch.object(openpencil, "_rodar", rodar):
            self.assertEqual(codigos(conferir(nos, self.marca, contraste=openpencil.contraste_do_fig(fig.name))), ["contraste"])

    def test_contraste_de_toda_pagina_e_nunca_passa_sem_medir(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("sem Pillow")
        texto = no("0001.0000.0000", "CLARO", "TEXT", 80, 100, 400, 60, [solido("#FBF7EF")], pg="DOIS", fs=40)
        nos = peca(no("0000.0000.0001", "OK", "TEXT", 80, 100, 400, 60, [solido("#FBF7EF")], fs=40),
                   no("0001.0000", "F2", "FRAME", pg="DOIS"), texto)
        arqs = []

        def falso(falha):
            def rodar(args, tempo):
                if args[0] == "export":
                    pagina, saida = {"__qa0": "PECAS", "__qa1": "DOIS"}[args[args.index("--page") + 1]], args[-1]
                    arqs.append(pagina)
                    if falha != "export":
                        Image.new("RGB", (1080, 1350), "#000000" if pagina == "PECAS" else "#FFFFFF").save(saida)
                return subprocess.CompletedProcess(args, 1 if args[0] == falha else 0, ORIGENS if args[0] == "eval" else "", "quebrou")
            return rodar

        with tempfile.NamedTemporaryFile(suffix=".fig") as fig:
            with mock.patch.object(openpencil, "_rodar", falso(None)):
                r = conferir(nos, self.marca, contraste=openpencil.contraste_do_fig(fig.name))
            self.assertEqual((list(dict.fromkeys(arqs)), codigos(r)), (["PECAS", "DOIS"], ["contraste"]))
            sem_origem = lambda args, tempo: subprocess.CompletedProcess(args, 0, "", "")
            with mock.patch.object(openpencil, "_rodar", sem_origem), self.assertRaises(QAErro):
                conferir(nos, self.marca, contraste=openpencil.contraste_do_fig(fig.name))
            for falha in ("eval", "export"):
                with mock.patch.object(openpencil, "_rodar", falso(falha)), self.assertRaises(QAErro):
                    conferir(nos, self.marca, contraste=openpencil.contraste_do_fig(fig.name))


if __name__ == "__main__":
    unittest.main()
