"""qa-marca peca.figcraft --kit <pasta|brand.yaml|kit.zip> [--json]. Saída 0 = aprovado; 1 = há erro; 2 = não conferiu."""
import argparse
import hashlib
import json
import os
import sys

from . import figcraft
from .cores import QAErro
from .kit import carregar, marca_do_kit
from .regras import Opcoes, conferir


def main(argv=None):
    ap = argparse.ArgumentParser(prog="qa-marca", description=__doc__)
    ap.add_argument("peca", help="arquivo .figcraft ou .fig")
    ap.add_argument("--kit", required=True)
    ap.add_argument("--ignorar", action="append", default=[])
    ap.add_argument("--descartar", action="append", default=[], help="página ou camada de topo com esta marca no começo ou no fim do nome é versão velha")
    ap.add_argument("--sem-contraste", action="store_true")
    ap.add_argument("--json", action="store_true", help="relatório para mandar à Torre")
    a = ap.parse_args(argv)
    try:
        marca = marca_do_kit(carregar(a.kit))
        if not marca.cores:
            raise QAErro(f"o kit {marca.id} não tem cor em HEX")
        with open(a.peca, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        rel = conferir(figcraft.camadas(a.peca), marca, a.peca, Opcoes(ignorar=tuple(a.ignorar), descartar=tuple(a.descartar)),
                       None if a.sem_contraste else figcraft.contraste_do_fig(a.peca))
        if a.sem_contraste:
            rel.aviso("contraste", "", "contraste não medido (--sem-contraste)")
    except Exception as e:  # o que quer que falhe, o relatório sai dizendo que não conferiu
        msg = str(e) if isinstance(e, (QAErro, OSError)) else f"o QA não rodou: {type(e).__name__}: {str(e)[:200]}"
        print(json.dumps({"ok": False, "achados": [{"nivel": "erro", "codigo": "execucao", "camada": "", "mensagem": msg}]}, ensure_ascii=False)
              if a.json else f"  ERRO  {msg}")
        return 2
    if a.json:
        print(json.dumps({"peca": os.path.basename(a.peca), "sha": sha, "kit": marca.id, **rel.dicionario()}, ensure_ascii=False))
    else:
        print(f"QA {os.path.basename(a.peca)} · kit {marca.id}")
        for x in rel.achados:
            print(f"  {x.nivel.upper():5} {x.mensagem}")
        if rel.aprovado:
            print("  APROVADO")
    return 0 if rel.aprovado else 1


if __name__ == "__main__":
    sys.exit(main())
