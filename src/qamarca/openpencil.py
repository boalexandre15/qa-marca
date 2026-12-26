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


# Onde caem as letras de cada tinta, num texto de várias: pinta só o grupo K e compara com a imagem sem texto.
MASCARA_JS = r"""
const textos=TEXTOS;
for(const p of figma.root.children) p.findAll(x=>x.type==='TEXT'&&textos[x.id]).forEach(t=>{
  const [grupos, visivel]=textos[t.id];
  const trechos=t.getStyledTextSegments(['fills']);
  t.strokes=[]; t.effects=[];
  trechos.forEach((s,i)=>t.setRangeFills(s.start,s.end,grupos[i]===K?[{type:'SOLID',color:{r:1,g:0,b:1}}]:[]));
  t.opacity=visivel;
});
return 1;
"""


def _mascaras(d, tmp, peca, indice, pagina, escala, fundo):
    """Uma máscara por grupo de tinta, nos textos da página com mais de uma. [] = nenhum texto assim."""
    from PIL import Image, ImageChops
    varios = {t["id"]: (grupos_de_tinta(t)[1], t["o"]) for t in textos_da_peca(peca, indice) if len(grupos_de_tinta(t)[0]) > 1}
    mascaras = []
    for k in range(max((max(g) + 1 for g, _ in varios.values()), default=0)):
        copia, png = os.path.join(d, "m.fig"), os.path.join(d, "m.png")
        shutil.copy2(tmp, copia)
        codigo = MASCARA_JS.replace("TEXTOS", json.dumps(varios)).replace("===K?", f"==={k}?")
        r = _rodar(["eval", copia, "-w", "--code", codigo], 300)
        if not r.returncode:
            r = _rodar(["export", copia, "--format", "png", "--scale", str(escala), "--page", pagina, "-o", png], 600)
        if r.returncode or not os.path.exists(png):
            raise QAErro(f"contraste não medido: máscara do texto de várias cores falhou: {(r.stderr or r.stdout)[-300:]}")
        imagem = Image.open(png).convert("RGB")
        if imagem.size != fundo.size:
            raise QAErro("contraste não medido: a máscara do texto de várias cores saiu em outro tamanho")
        difere = ImageChops.difference(imagem, fundo)
        r_, g_, b_ = difere.split()
        mascaras.append(ImageChops.lighter(ImageChops.lighter(r_, g_), b_).point(lambda v: 255 if v > 24 else 0))
        os.remove(png)
    return mascaras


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
            for i, indice in enumerate(paginas):
                nome = next(n["pg"] for n in peca.camadas if n["z"].split(".")[0] == indice)
                pagina = f"__qa{int(indice)}"  # nome único: o export escolhe a página pelo nome
                png = os.path.join(d, f"{i}.png")
                escala = 1
                r = _rodar(["export", tmp, "--format", "png", "--scale", "1", "--page", pagina, "-o", png], 600)
                cabe = _escala_que_cabe(f"{r.stderr or ''}{r.stdout or ''}") if r.returncode else None
                if cabe:  # livro ou apresentação: o fundo se mede igual numa imagem menor
                    escala = round(cabe, 3)
                    r = _rodar(["export", tmp, "--format", "png", "--scale", str(escala), "--page", pagina, "-o", png], 600)
                if r.returncode or not os.path.exists(png):
                    raise QAErro(f"contraste não medido: export da página {nome} falhou: {(r.stderr or r.stdout)[-300:]}")
                fundo = Image.open(png).convert("RGB")
                medir(peca, fundo, rel, indice, escala, origens[indice], _mascaras(d, tmp, peca, indice, pagina, escala, fundo))
    return passo
