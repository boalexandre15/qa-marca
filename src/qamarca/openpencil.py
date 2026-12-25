"""Leitor de .fig pelo CLI `openpencil` (variável QA_MARCA_OPENPENCIL para outro caminho)."""
import json
import os
import re
import shutil
import subprocess
import tempfile

from .contraste import medir, paginas_com_texto
from .cores import QAErro

JS = r"""
const out=[];
function cor(c,a){return {r:Math.round(c.r*255),g:Math.round(c.g*255),b:Math.round(c.b*255),a:(c.a===undefined?1:c.a)*(a===undefined?1:a)}}
function mcn(n){ if(n.type!=='INSTANCE') return null; const m=n.mainComponent; if(!m) return ''; return (m.parent&&m.parent.type==='COMPONENT_SET')?m.parent.name:m.name; }
function walk(n,z,pai,pg){
  const b=n.absoluteBoundingBox||{x:n.x||0,y:n.y||0,width:n.width||0,height:n.height||0};
  const f=[];
  for(const p of (Array.isArray(n.fills)?n.fills:[])){ if(p.visible===false) continue;
    if(p.type==='SOLID') f.push({t:'s',c:[cor(p.color,p.opacity)]});
    else if(p.type&&p.type.startsWith('GRADIENT')) f.push({t:'g',k:p.type,c:p.gradientStops.map(s=>Object.assign(cor(s.color,p.opacity),{p:s.position})),m:p.gradientTransform});
    else if(p.type==='IMAGE') f.push({t:'i'});}
  const s=[]; for(const p of (Array.isArray(n.strokes)?n.strokes:[])){ if(p.visible!==false&&p.type==='SOLID') s.push(cor(p.color,p.opacity));}
  out.push({kit:(n.getPluginData?n.getPluginData('kit'):''),fs:(typeof n.fontSize==='number'?n.fontSize:null),fw:(typeof n.fontWeight==='number'?n.fontWeight:null),id:n.id,n:n.name,ty:n.type,z:z,pai:pai,pg:pg,mc:mcn(n),x:b.x,y:b.y,w:b.width,h:b.height,o:(n.opacity===undefined?1:n.opacity),v:n.visible!==false,f:f,s:s});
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


def camadas(fig):
    r = _rodar(["eval", fig, "--code", JS], 300)
    txt = r.stdout.strip()
    try:
        dado = json.loads(txt)
        return json.loads(dado) if isinstance(dado, str) else dado
    except json.JSONDecodeError:
        raise QAErro(f"openpencil eval falhou: {(r.stderr or txt)[:400]}") from None


def _escala_que_cabe(saida):
    """O export recusa PNG acima de um teto de pixels e diz o tamanho pedido: a escala que cabe, ou None."""
    m = re.search(r"at most (\d+) pixels.*?would be (\d+) by (\d+)", saida, re.S)
    return (0.95 * int(m[1]) / (int(m[2]) * int(m[3]))) ** 0.5 if m else None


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
            r = _rodar(["eval", tmp, "-w", "--code",
                        "const alvo=" + json.dumps(paginas) + "; let n=0; figma.root.children.filter(p=>alvo.includes(p.name))"
                        ".forEach(p=>p.findAll(x=>x.type==='TEXT').forEach(t=>{t.opacity=0;n++})); return n"], 300)
            if r.returncode:
                raise QAErro(f"contraste não medido: openpencil eval falhou: {(r.stderr or r.stdout)[-300:]}")
            for i, pagina in enumerate(paginas):
                png = os.path.join(d, f"{i}.png")
                escala = 1
                r = _rodar(["export", tmp, "--format", "png", "--scale", "1", "--page", pagina, "-o", png], 600)
                cabe = _escala_que_cabe(f"{r.stderr or ''}{r.stdout or ''}") if r.returncode else None
                if cabe:  # livro ou apresentação: o fundo se mede igual numa imagem menor
                    escala = round(cabe, 3)
                    r = _rodar(["export", tmp, "--format", "png", "--scale", str(escala), "--page", pagina, "-o", png], 600)
                if r.returncode or not os.path.exists(png):
                    raise QAErro(f"contraste não medido: export da página {pagina} falhou: {(r.stderr or r.stdout)[-300:]}")
                medir(peca, Image.open(png), rel, pagina, escala)
    return passo
