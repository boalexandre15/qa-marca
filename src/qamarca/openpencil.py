"""Leitor de .fig pelo CLI `openpencil` (variável QA_MARCA_OPENPENCIL para outro caminho)."""
import json
import os
import re
import shutil
import subprocess
import tempfile

from .contraste import grupos_de_tinta, medir, paginas_com_texto, textos_da_peca
from .cores import QAErro

JS = r"""
const out=[];
function cor(c,a){return {r:Math.round(c.r*255),g:Math.round(c.g*255),b:Math.round(c.b*255),a:(c.a===undefined?1:c.a)*(a===undefined?1:a)}}
function mcn(n){ if(n.type!=='INSTANCE') return null; const m=n.mainComponent; if(!m) return ''; return (m.parent&&m.parent.type==='COMPONENT_SET')?m.parent.name:m.name; }
function tintas(l){ const f=[];
  for(const p of (Array.isArray(l)?l:[])){ if(p.visible===false) continue;
    if(p.type==='SOLID') f.push({t:'s',c:[cor(p.color,p.opacity)]});
    else if(p.type&&p.type.startsWith('GRADIENT')) f.push({t:'g',k:p.type,c:p.gradientStops.map(s=>Object.assign(cor(s.color,p.opacity),{p:s.position})),m:p.gradientTransform});
    else if(p.type==='IMAGE') f.push({t:'i'});}
  return f; }
function walk(n,z,pai,pg){
  const b=n.absoluteBoundingBox||{x:n.x||0,y:n.y||0,width:n.width||0,height:n.height||0};
  const f=tintas(n.fills);
  let tr=null;
  if(n.type==='TEXT'&&n.getStyledTextSegments){ const t=n.getStyledTextSegments(['fills']).map(x=>tintas(x.fills));
    if(t.some(x=>JSON.stringify(x)!==JSON.stringify(f))) tr=t; }
  const s=[]; for(const p of (Array.isArray(n.strokes)?n.strokes:[])){ if(p.visible!==false&&p.type==='SOLID') s.push(cor(p.color,p.opacity));}
  out.push({kit:(n.getPluginData?n.getPluginData('kit'):''),fs:(typeof n.fontSize==='number'?n.fontSize:null),fw:(typeof n.fontWeight==='number'?n.fontWeight:null),id:n.id,n:n.name,ty:n.type,z:z,pai:pai,pg:pg,mc:mcn(n),x:b.x,y:b.y,w:b.width,h:b.height,o:(n.opacity===undefined?1:n.opacity),v:n.visible!==false,f:f,s:s,tr:tr});
  if(n.children) n.children.forEach((k,i)=>walk(k,z+'.'+String(i).padStart(4,'0'),n.id,pg));
}
figma.root.children.forEach((p,i)=>walk(p,String(i).padStart(4,'0'),null,p.name));
return JSON.stringify(out);
"""


def _rodar(args, tempo):
    try:
        return subprocess.run([os.environ.get("QA_MARCA_OPENPENCIL", "openpencil"), *args], capture_output=True, text=True, timeout=tempo)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise QAErro(f"openpencil não rodou: {e}") from None


def _json(saida):
    dado = json.loads(saida.strip())
    return json.loads(dado) if isinstance(dado, str) else dado


def camadas(fig):
    r = _rodar(["eval", fig, "--code", JS], 300)
    txt = r.stdout.strip()
    try:
        return _json(txt)
    except json.JSONDecodeError:
        raise QAErro(f"openpencil eval falhou: {(r.stderr or txt)[:400]}") from None


def _escala_que_cabe(saida):
    """O export recusa PNG acima de um teto de pixels e diz o tamanho pedido: a escala que cabe, ou None."""
    m = re.search(r"at most (\d+) pixels.*?would be (\d+) by (\d+)", saida, re.S)
    return (0.95 * int(m[1]) / (int(m[2]) * int(m[3]))) ** 0.5 if m else None


# Na cópia: esconde a versão velha, apaga os textos e crava um marco de 1 px acima e à esquerda de tudo o que aparece.
# O export começa no que se vê (camada velha, sombra e vazamento contam, oculto não); com o marco, o canto é conhecido.
PREPARAR_JS = r"""
const velhas=new Set(VELHAS), origem={};
figma.root.children.forEach((p,i)=>{
  if(!ALVO.includes(i)) return;
  p.name='__qa'+i;
  p.findAll(x=>velhas.has(x.id)).forEach(x=>{x.visible=false});
  p.findAll(x=>x.type==='TEXT').forEach(t=>{t.opacity=0});
  let x=Infinity, y=Infinity, folga=400;
  const andar=n=>{ if(n.visible===false) return;
    const b=n.absoluteBoundingBox; if(b){x=Math.min(x,b.x); y=Math.min(y,b.y)}
    for(const e of (n.effects||[])) if(e.visible!==false) folga=Math.max(folga,400+2*((e.radius||0)+(e.spread||0))+Math.abs((e.offset||{}).x||0)+Math.abs((e.offset||{}).y||0));
    if(!(n.clipsContent&&['FRAME','COMPONENT','INSTANCE'].includes(n.type))) (n.children||[]).forEach(andar); };
  p.children.forEach(andar);
  const m=figma.createRectangle(); p.appendChild(m); m.name='__qa_marco'; m.resize(1,1);
  m.x=Math.floor(x)-folga; m.y=Math.floor(y)-folga; m.fills=[{type:'SOLID',color:{r:0,g:0,b:0}}];
  origem[i]=[m.x,m.y];
});
return JSON.stringify(origem);
"""


# Os textos medidos, opacos (e os pais também: a opacidade real entra na conta). Com TINTA, pinta só o grupo K
# dessa cor: preto e branco dão a cobertura das letras sem depender do fundo. Sem TINTA, fica a tinta real.
LETRAS_JS = r"""
const textos=TEXTOS, tinta=TINTA;
for(const p of figma.root.children) p.findAll(x=>x.type==='TEXT'&&textos[x.id]).forEach(t=>{
  if(tinta){ const grupos=textos[t.id], trechos=t.getStyledTextSegments(['fills']), cheia={type:'SOLID',color:tinta};
    t.fills=[cheia];  // texto só com contorno não tem base para o trecho pintar
    trechos.forEach((s,i)=>t.setRangeFills(s.start,s.end,[(grupos[i]||0)===K?cheia:{...cheia,opacity:0}])); }
  t.strokes=[]; t.effects=[];
  for(let n=t;n&&n.type!=='CANVAS'&&n.type!=='PAGE';n=n.parent) n.opacity=1;
});
return 1;
"""


def _exportar(arq, pagina, escala, png):
    return _rodar(["export", arq, "--format", "png", "--scale", str(escala), "--page", pagina, "-o", png], 600)


def _letras(d, tmp, peca, fundos):
    """Para cada página de `fundos` {índice: (imagem, escala)}: as máscaras e os pretos por grupo de tinta e, se há
    degradê, a imagem com a tinta real."""
    from PIL import Image, ImageChops
    textos = {t["id"]: t for i in fundos for t in textos_da_peca(peca, i)}
    grupos = {i: grupos_de_tinta(t)[1] for i, t in textos.items()}
    total = max((max(g, default=0) + 1 for g in grupos.values()), default=0)
    degrade = any(f["t"] == "g" for t in textos.values() for trecho in grupos_de_tinta(t)[0] for f in trecho)

    def variante(k, tinta):
        copia = os.path.join(d, "m.fig")
        shutil.copy2(tmp, copia)
        codigo = (LETRAS_JS.replace("TEXTOS", json.dumps(grupos)).replace("TINTA", json.dumps(tinta))
                  .replace("===K?", f"==={k}?"))
        r = _rodar(["eval", copia, "-w", "--code", codigo], 300)
        imagens = {}
        for i, (fundo, escala) in fundos.items():
            png = os.path.join(d, "m.png")
            if not r.returncode:
                r = _exportar(copia, f"__qa{int(i)}", escala, png)
            if r.returncode or not os.path.exists(png):
                raise QAErro(f"contraste não medido: máscara das letras falhou: {(r.stderr or r.stdout)[-300:]}")
            # o canto de cima é o marco, igual ao do fundo; o outro lado é acertado pelo tamanho dele
            imagens[i] = Image.open(png).convert("RGB").crop((0, 0, *fundo.size))
            os.remove(png)
        return imagens

    saida = {i: {"mascaras": [], "pretos": [], "pintado": None} for i in fundos}
    for k in range(total):
        preto = variante(k, {"r": 0, "g": 0, "b": 0})
        branco = variante(k, {"r": 1, "g": 1, "b": 1})
        for i in fundos:
            r_, g_, b_ = ImageChops.difference(branco[i], preto[i]).split()
            saida[i]["mascaras"].append(ImageChops.lighter(ImageChops.lighter(r_, g_), b_))
            saida[i]["pretos"].append(preto[i])
    if degrade:
        for i, imagem in variante(0, None).items():
            saida[i]["pintado"] = imagem
    return saida


def contraste_do_fig(fig):
    """Exporta cada página com texto, sem os textos (numa cópia), e mede o contraste. Não mediu = QAErro."""
    def passo(peca, rel):
        paginas = paginas_com_texto(peca)
        if not paginas:
            return
        try:
            from PIL import Image
        except ImportError:
            raise QAErro("contraste não medido: falta o Pillow (pip install pillow)") from None
        with tempfile.TemporaryDirectory() as d:
            tmp = os.path.join(d, "f.fig")
            shutil.copy2(fig, tmp)
            codigo = PREPARAR_JS.replace("VELHAS", json.dumps(sorted(peca.velhas))).replace("ALVO", json.dumps([int(p) for p in paginas]))
            r = _rodar(["eval", tmp, "-w", "--code", codigo], 300)
            if r.returncode:
                raise QAErro(f"contraste não medido: openpencil eval falhou: {(r.stderr or r.stdout)[-300:]}")
            try:
                origens = _json(r.stdout)
                origens = {p: tuple(origens[str(int(p))]) for p in paginas}
            except (json.JSONDecodeError, KeyError, TypeError):
                raise QAErro(f"contraste não medido: openpencil eval sem a origem das páginas: {(r.stderr or r.stdout)[-300:]}") from None
            fundos = {}
            for i, indice in enumerate(paginas):
                nome = next(n["pg"] for n in peca.camadas if n["z"].split(".")[0] == indice)
                pagina = f"__qa{int(indice)}"  # nome único: o export escolhe a página pelo nome
                png = os.path.join(d, f"{i}.png")
                escala = 1
                r = _exportar(tmp, pagina, 1, png)
                cabe = _escala_que_cabe(f"{r.stderr or ''}{r.stdout or ''}") if r.returncode else None
                if cabe:  # livro ou apresentação: o fundo se mede igual numa imagem menor
                    escala = round(cabe, 3)
                    r = _exportar(tmp, pagina, escala, png)
                if r.returncode or not os.path.exists(png):
                    raise QAErro(f"contraste não medido: export da página {nome} falhou: {(r.stderr or r.stdout)[-300:]}")
                fundos[indice] = (Image.open(png).convert("RGB"), escala)
            letras = _letras(d, tmp, peca, fundos)
            for indice, (fundo, escala) in fundos.items():
                medir(peca, fundo, rel, indice, escala, origens[indice], **letras[indice])
    return passo
