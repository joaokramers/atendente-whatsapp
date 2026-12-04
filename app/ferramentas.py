# Funções que o modelo pode chamar, se o cliente listar o nome em clientes.json.
# A descrição é o que o modelo lê para decidir se a pergunta pede essa função.
import logging
from collections.abc import Callable
from dataclasses import dataclass

from pydantic_ai.toolsets import FunctionToolset

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Definicao:
    funcao: Callable
    descricao: str


_registro: dict[str, Definicao] = {}


def ferramenta(descricao: str):
    """Registra a função com o nome dela. A descrição vai para o modelo, não para o cliente."""

    def decorador(funcao: Callable) -> Callable:
        texto = descricao.strip()
        if not texto:
            raise ValueError(f"A ferramenta {funcao.__name__} precisa de uma descrição.")
        _registro[funcao.__name__] = Definicao(funcao=funcao, descricao=texto)
        return funcao

    return decorador


def existe(nome: str) -> bool:
    return nome in _registro


def nomes() -> list[str]:
    return list(_registro)


def toolset_do_cliente(nomes_escolhidos: tuple[str, ...]) -> FunctionToolset | None:
    """Só as funções deste cliente. Vazio se ele não tiver nenhuma."""
    if not nomes_escolhidos:
        return None
    toolset = FunctionToolset()
    for nome in nomes_escolhidos:
        definicao = _registro.get(nome)
        if definicao is None:
            log.error("Ferramenta %r não está registrada.", nome)
            continue
        toolset.add_function(definicao.funcao, name=nome, description=definicao.descricao)
    if not toolset.tools:
        return None
    return toolset
