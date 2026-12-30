"""Um teste por defeito já encontrado. Só a marca fictícia "Padaria Aurora"."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

AQUI = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(AQUI, "..", "src"))
sys.path.insert(0, AQUI)

from qamarca import Opcoes, QAErro, conferir, marca_do_kit  # noqa: E402
from qamarca import figcraft
from qamarca.cli import main  # noqa: E402
from qamarca.kit import com_submarca, submarca, submarcas, submarcas_no_caminho  # noqa: E402
from qamarca.regras import descartada  # noqa: E402
from test_qa import KIT, codigos, no, peca, solido  # noqa: E402

OP = os.environ.get("QA_MARCA_OPENPENCIL", "openpencil")
EXEMPLO = os.path.join(AQUI, "..", "exemplo")


class TestRegras(unittest.TestCase):
    def setUp(self):
        self.marca = marca_do_kit(KIT)

    def lamina_1440(self, *extra):
        nos = [no("0000", "PECAS", "CANVAS", w=0, h=0), no("0000.0000", "POST_ALTO", "FRAME", h=1440, f=[solido("#3B1F12")]),
               no("0000.0000.0000", "LOGO", "FRAME", 20, 20, 900, 60)]
        return nos + list(extra)

    def test_frame_solto_dentro_nao_toma_o_lugar_da_lamina(self):
        for extra in ((), (no("0000.0000.0001", "SELO", "FRAME", 400, 400, 200, 200),)):
            self.assertEqual(codigos(conferir(self.lamina_1440(*extra), self.marca)), ["logo", "margem"])

    def test_lamina_fora_dos_formatos_ao_lado_de_uma_conhecida(self):
        nos = self.lamina_1440(no("0000.0001", "FEED", "FRAME", 1200, f=[solido("#3B1F12")]))
        self.assertEqual(codigos(conferir(nos, self.marca)), ["logo", "margem"])

    def test_prancha_com_laminas_dentro(self):
        nos = [no("0000", "PECAS", "CANVAS", w=0, h=0), no("0000.0000", "PRANCHA", "FRAME", w=4000, h=2000),
               no("0000.0000.0000", "A", "FRAME", h=1440), no("0000.0000.0000.0000", "LOGO", "FRAME", 20, 20, 900, 60)]
        self.assertEqual(codigos(conferir(nos, self.marca)), ["logo", "margem"])

    def test_grupo_ou_frame_oculto_oculta_os_filhos(self):
        oculto = no("0000.0000.0001", "VARIACAO", "FRAME", w=10, h=10)
        oculto["v"] = False
        nos = peca(oculto, no("0000.0000.0001.0000", "R", w=10, h=10, f=[solido("#00FF00")]))
        self.assertTrue(conferir(nos, self.marca).aprovado)

    def test_ignorada_fica_fora_e_nao_vira_logo(self):
        nos = peca(no("0000.0000.0001", "MOCKUP", "FRAME", 10, 10, 700, 500),
                   no("0000.0000.0001.0000", "T", "TEXT", 12, 12, 100, 40, [solido("#00FF00")]))
        self.assertTrue(conferir(nos, self.marca, opcoes=Opcoes(ignorar=("MOCKUP",))).aprovado)
        self.assertIn("cor", codigos(conferir(nos, self.marca)))

    def test_descarte_so_de_topo_e_por_palavra(self):
        descartar = Opcoes(descartar=("_ANTERIOR", "DESCARTAD"))
        verde = [solido("#00FF00")]
        for nome in ("FAIXA_ANTERIOR", "Lixo descartado no lugar certo"):
            nos = peca(no("0000.0000.0001", nome, w=10, h=10, f=verde))  # dentro da lâmina: sai na arte, é conferida
            self.assertEqual(codigos(conferir(nos, self.marca, opcoes=descartar)), ["cor"], nome)
        for nome, velha in (("FEED_ANTERIOR", True), ("FEED_ANTERIOR_V2", True), ("ANTERIOR - FEED", True), ("Descartados", True),
                            ("FEED DESCARTADA 2", True), ("KIT V01 (DESCARTADA, fora do padrão)", True),
                            ("_ANTERIORES", False), ("Lixo descartado no lugar certo", False),
                            ("POSTERIOR", False), ("SEMANTERIOR", False)):
            self.assertEqual(descartada(nome, descartar.descartar), velha, nome)
        topo = peca() + [no("0000.0001", "FEED_ANTERIOR", "FRAME", -1200, f=verde)]
        self.assertTrue(conferir(topo, self.marca, opcoes=descartar).aprovado)
        secao = peca() + [no("0000.0001", "VERSOES", "SECTION"), no("0000.0001.0000", "FEED_ANTERIOR", "FRAME", f=verde)]
        self.assertTrue(conferir(secao, self.marca, opcoes=descartar).aprovado)

    def test_hex_da_paleta_com_restricao_de_uso_avisa(self):
        kit = {**KIT, "restrictions": [{"id": "x", "name": "Nunca usar o amarelo #F2C14E fora de peça da linha Café"}]}
        marca = marca_do_kit(kit)
        self.assertIn("#F2C14E", marca.cores)
        nos = peca(no("0000.0000.0001", "SELO", w=10, h=10, f=[solido("#F2C14E")]))
        filha = com_submarca(marca, marca_do_kit({"id": "cafe", "colors": []}))
        rel = conferir(nos, marca)
        self.assertTrue(rel.aprovado)
        self.assertEqual([(a.codigo, a.nivel) for a in rel.achados if "restrição" in a.mensagem], [("cor", "aviso")])
        self.assertEqual(filha.condicionais, marca.condicionais)
        self.assertEqual(conferir(peca(), marca).avisos, [])

    def test_chave_de_topo_digitada_errada(self):
        for chave in ("restriction", "Restrictions", "color"):
            with self.assertRaises(QAErro, msg=chave):
                marca_do_kit({**KIT, chave: []})
        marca_do_kit({**KIT, "brand": {}, "pieces": [], "anotacao": "x"})


class TestSubmarcas(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        for pasta, mae in (("aurora", ""), ("aurora-co", "aurora"), ("aurora-mais", "aurora"), ("aurora-vila-daserra", "aurora"),
                           ("forno-azul", "aurora"), ("outra", "")):
            os.mkdir(os.path.join(self.d.name, pasta))
            with open(os.path.join(self.d.name, pasta, "brand.yaml"), "w") as f:
                f.write("sotaque: 1\nbrand:\n  name: x\n" + (f"  parent: {mae}\n" if mae else ""))

    def test_parent_vale_sem_prefixo(self):
        self.assertIn("forno-azul", submarcas(self.d.name, "aurora"))
        self.assertNotIn("outra", submarcas(self.d.name, "aurora"))
        self.assertEqual(submarca(self.d.name, "aurora", "Forno Azul"), "forno-azul")
        self.assertEqual(submarca(self.d.name, "aurora", "Vila Daserra"), "aurora-vila-daserra")
        self.assertIsNone(submarca(self.d.name, "aurora", "Aurora"))

    def test_caminho_casa_por_palavra_nao_por_trecho(self):
        achar = lambda c: submarcas_no_caminho(self.d.name, "aurora", c)
        for nada in ("/p/Aurora/post.fig", "/p/Aurora/post_comunicado.fig", "/p/Aurora/campanha_mais_prazo.fig", "/p/Aurora/conceito_co.fig"):
            self.assertEqual(achar(nada), [], nada)
        self.assertEqual(achar("/p/Aurora/CO/post.fig"), ["aurora-co"])
        self.assertEqual(achar("/p/Aurora/Aurora+/post.fig"), ["aurora-mais"])
        self.assertEqual(achar("/p/Aurora/POSTS/VILA_DASERRA_FEED.fig"), ["aurora-vila-daserra"])
        self.assertEqual(achar("/p/Aurora/VilaDaSerra2/post.fig"), ["aurora-vila-daserra"])
        self.assertEqual(achar("/p/Aurora/BOOK_VILA_DA_SERRA.fig"), ["aurora-vila-daserra"])
        self.assertEqual(achar("/p/Aurora/FORNO_AZUL/post.fig"), ["forno-azul"])


@unittest.skipUnless(shutil.which(OP) and shutil.which(figcraft._cli()), "precisa do openpencil (estraga a peça) e do figcraft-cli (lê)")
class TestNoArquivo(unittest.TestCase):
    """Cada caso parte da peça de exemplo aprovada, estraga de um jeito e confere o .fig de verdade."""

    PRE = ("const p=figma.root.children[0], feed=p.findOne(n=>n.name==='FEED'), t=p.findOne(n=>n.name==='TITULO');"
           "const fundo={type:'SOLID',color:feed.fills[0].color}, claro={type:'SOLID',color:t.fills[0].color};"
           "const branco={type:'SOLID',color:{r:1,g:1,b:1}};"
           "const caixa=(pai,x,y,w,h,pinta,nome)=>{const r=figma.createFrame();pai.appendChild(r);r.name=nome;r.resize(w,h);"
           "r.x=x;r.y=y;r.fills=[pinta];return r};")

    def rodar(self, js, *args):
        with tempfile.TemporaryDirectory() as d:
            fig = os.path.join(d, "p.fig")
            shutil.copy2(os.path.join(EXEMPLO, "certa.fig"), fig)
            r = subprocess.run([OP, "eval", fig, "-w", "--code", self.PRE + js], capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stderr or r.stdout)
            saida = io.StringIO()
            with contextlib.redirect_stdout(saida):
                rc = main([fig, "--kit", os.path.join(EXEMPLO, "padaria-aurora"), "--json", *args])
            rel = json.loads(saida.getvalue())
            return rc, rel["achados"]

    def reprova_contraste(self, js, *args):
        rc, achados = self.rodar(js, *args)
        self.assertEqual((rc, sorted({a["codigo"] for a in achados if a["nivel"] == "erro"})), (1, ["contraste"]), achados)

    def passa(self, js, *args):
        rc, achados = self.rodar(js, *args)
        self.assertEqual(rc, 0, achados)

    # texto claro sobre um bloco claro: o 1,0:1 que as camadas velhas e as sombras escondiam
    BLOCO = "caixa(feed,t.x-10,t.y-10,t.width+20,t.height+20,claro,'BLOCO');feed.appendChild(t);"

    def test_versao_descartada_nao_desloca_a_medicao(self):
        for x, y in ((-1200, 0), (0, -1500)):
            self.reprova_contraste(self.BLOCO + f"caixa(p,{x},{y},1080,1350,fundo,'FEED_ANTERIOR')", "--descartar", "_ANTERIOR")

    def test_sombra_e_vazamento_nao_deslocam_a_medicao(self):
        self.reprova_contraste(self.BLOCO + "feed.effects=[{type:'DROP_SHADOW',color:{r:0,g:0,b:0,a:1},offset:{x:-600,y:-600},"
                               "radius:40,visible:true,blendMode:'NORMAL'}]")
        self.reprova_contraste(self.BLOCO + "feed.clipsContent=false;caixa(feed,-700,0,100,100,fundo,'FORA')")
        self.passa("caixa(p,-1200,0,1080,1350,branco,'RASCUNHO').visible=false")

    def test_opacidade_e_alfa_do_texto(self):
        self.reprova_contraste("t.opacity=0.08")
        self.reprova_contraste("t.fills=[{...claro,opacity:0.08}]")
        self.reprova_contraste("const g=caixa(feed,0,0,1080,1350,fundo,'GRUPO');g.fills=[];g.appendChild(t);g.opacity=0.08")

    def test_degrade_contorno_e_duas_tintas(self):
        cor = "const c={...fundo.color,a:1};"
        self.reprova_contraste(cor + "t.fills=[{type:'GRADIENT_LINEAR',gradientStops:[{color:c,position:0},{color:c,position:1}],"
                               "gradientTransform:[[1,0,0],[0,1,0]]}]")
        self.reprova_contraste("t.fills=[];t.strokes=[fundo];t.strokeWeight=1")
        self.reprova_contraste("t.fills=[claro,fundo]")
        rc, achados = self.rodar("t.fills=[]")
        self.assertEqual((rc, [a["codigo"] for a in achados]), (0, ["contraste"]))
        self.assertEqual(achados[0]["nivel"], "aviso")

    def test_degrade_com_uma_ponta_fraca_so_avisa(self):
        rc, achados = self.rodar("t.fills=[{type:'GRADIENT_LINEAR',gradientStops:[{color:{...claro.color,a:1},position:0},"
                                 "{color:{...fundo.color,a:1},position:1}],gradientTransform:[[1,0,0],[0,1,0]]}]")
        self.assertEqual((rc, [(a["codigo"], a["nivel"]) for a in achados]), (0, [("contraste", "aviso")]), achados)

    def degrade(self, *paradas):
        lista = ",".join(f"{{color:{{...{c}.color,a:1}},position:{p}}}" for c, p in paradas)
        return f"t.fills=[{{type:'GRADIENT_LINEAR',gradientStops:[{lista}],gradientTransform:[[1,0,0],[0,1,0]]}}];"

    def test_degrade_quase_todo_invisivel(self):
        self.reprova_contraste(self.degrade(("fundo", 0), ("fundo", 0.33), ("fundo", 0.66), ("fundo", 0.99), ("claro", 1)))

    def test_degrade_camuflado_nas_duas_metades(self):
        # cada metade do degradê cai sobre a cor igual à dela
        self.reprova_contraste("caixa(feed,t.x+t.width/2,t.y-10,t.width/2+20,t.height+20,claro,'BLOCO');feed.appendChild(t);"
                               + self.degrade(("fundo", 0), ("fundo", 0.49), ("claro", 0.51), ("claro", 1)))

    def test_degrade_legivel_onde_cai_passa(self):
        rc, achados = self.rodar("caixa(feed,t.x+t.width/2,t.y-10,t.width/2+20,t.height+20,claro,'BLOCO');feed.appendChild(t);"
                                 + self.degrade(("claro", 0), ("claro", 0.49), ("fundo", 0.51), ("fundo", 1)))
        self.assertEqual((rc, [a["nivel"] for a in achados]), (0, ["aviso"]), achados)

    def test_duas_tintas_em_grupo_quase_transparente(self):
        self.reprova_contraste("t.setRangeFills(0,3,[{...claro,opacity:0.99}]);"
                               "const g=caixa(feed,0,0,1080,1350,fundo,'GRUPO');g.fills=[];g.appendChild(t);g.opacity=0.08")

    def test_texto_coberto_nao_passa_calado(self):
        rc, achados = self.rodar("caixa(feed,t.x-10,t.y-10,t.width+20,t.height+20,fundo,'TAMPA')")
        self.assertIn("letras não localizadas", " ".join(a["mensagem"] for a in achados))

    def test_bloco_so_na_sobra_da_caixa_nao_reprova(self):
        # caixa bem mais larga que as letras: o bloco claro na sobra vazia não tem letra em cima
        self.passa("t.textAutoResize='NONE';t.resize(t.width+500,t.height);"
                   "caixa(feed,t.x+t.width-300,t.y,300,t.height,claro,'BLOCO');feed.appendChild(t)")

    def test_placeholder_so_rebaixa_o_texto_sobre_ele(self):
        # o IMAGEM_A_GERAR está em outra lâmina: o texto ilegível desta continua erro
        self.reprova_contraste("t.fills=[fundo];caixa(p,1200,0,1080,1350,fundo,'FEED2');"
                               "const f=p.findOne(n=>n.name==='FEED2');caixa(f,0,0,1080,600,fundo,'IMAGEM_A_GERAR 01')")
        rc, achados = self.rodar("t.fills=[fundo];caixa(feed,0,0,1080,1350,fundo,'IMAGEM_A_GERAR 01');feed.appendChild(t)")
        self.assertEqual((rc, [(a["codigo"], a["nivel"]) for a in achados]), (0, [("contraste", "aviso")]), achados)

    def test_cor_e_contraste_por_trecho(self):
        rc, achados = self.rodar("t.setRangeFills(0,3,[{type:'SOLID',color:{r:0,g:1,b:0}}])")
        self.assertEqual((rc, [a["codigo"] for a in achados]), (1, ["cor"]), achados)
        self.reprova_contraste("t.setRangeFills(0,3,[fundo])")

    def test_trecho_e_medido_onde_as_letras_dele_caem(self):
        # "Pão" escuro sobre um bloco claro e o resto claro sobre o fundo escuro: cada tinta legível onde está
        bloco = "caixa(feed,t.x-10,t.y-10,{},t.height+20,claro,'BLOCO');feed.appendChild(t);t.setRangeFills(0,3,[fundo])"
        self.passa(bloco.format("t.width*0.42"))
        self.reprova_contraste(bloco.format("t.width+20"))

    def test_paginas_com_o_mesmo_nome(self):
        js = ("const q=figma.createPage();q.name=p.name;const f=caixa(q,0,0,1080,1350,claro,'FEED2');"
              "const c=t.clone();f.appendChild(c);c.fills=[claro]")
        self.reprova_contraste(js)


if __name__ == "__main__":
    unittest.main()
