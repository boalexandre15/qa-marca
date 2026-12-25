"""QA de marca: confere uma peça contra o kit da marca e devolve aprovado ou a lista de erros."""
from .cores import QAErro
from .kit import Marca, carregar, marca_do_kit
from .regras import Opcoes, Relatorio, conferir

__all__ = ["QAErro", "Marca", "carregar", "marca_do_kit", "Opcoes", "Relatorio", "conferir"]
