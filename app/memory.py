# Guarda e recupera o histórico de conversa de cada contato, em arquivos JSON. Peça: código.
import asyncio
import re
from collections import defaultdict
from pathlib import Path

from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    RetryPromptPart,
    ToolReturnPart,
    UserPromptPart,
)

LIMITE_MENSAGENS = 30
PASTA_HISTORICO = Path(__file__).resolve().parent.parent / "historico"


_travas: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _chave(sessao: str, contato: str) -> str:
    return f"{sessao}\n{contato}"


def trava_do_contato(sessao: str, contato: str) -> asyncio.Lock:
    """Uma trava por sessão e contato: quem lê e grava o histórico dele segura essa trava."""
    return _travas[_chave(sessao, contato)]


def _nome_seguro(texto: str) -> str:
    return re.sub(r"[^\w.@-]", "_", texto)


def _caminho(sessao: str, contato: str) -> Path:
    return PASTA_HISTORICO / _nome_seguro(sessao) / f"{_nome_seguro(contato)}.json"


def _e_mensagem_do_cliente(mensagem: ModelMessage) -> bool:
    if not isinstance(mensagem, ModelRequest):
        return False
    tem_texto_do_cliente = any(isinstance(p, UserPromptPart) for p in mensagem.parts)
    tem_retorno_de_tool = any(
        isinstance(p, (ToolReturnPart, RetryPromptPart)) for p in mensagem.parts
    )
    return tem_texto_do_cliente and not tem_retorno_de_tool


def _limitar(mensagens: list[ModelMessage]) -> list[ModelMessage]:
    if len(mensagens) <= LIMITE_MENSAGENS:
        return mensagens
    recorte = mensagens[-LIMITE_MENSAGENS:]
    while recorte and not _e_mensagem_do_cliente(recorte[0]):
        recorte = recorte[1:]
    return recorte


def pegar_historico(sessao: str, contato: str) -> list[ModelMessage]:
    caminho = _caminho(sessao, contato)
    if not caminho.exists():
        return []
    return ModelMessagesTypeAdapter.validate_json(caminho.read_bytes())


def salvar_historico(sessao: str, contato: str, mensagens: list[ModelMessage]) -> None:
    caminho = _caminho(sessao, contato)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(ModelMessagesTypeAdapter.dump_json(_limitar(mensagens)))


def existe_historico(sessao: str, contato: str) -> bool:
    return _caminho(sessao, contato).exists()


def caminho_pausa(sessao: str, contato: str) -> Path:
    return _caminho(sessao, contato).with_suffix(".pausa")


def adicionar_ao_historico(sessao: str, contato: str, novas: list[ModelMessage]) -> None:
    salvar_historico(sessao, contato, pegar_historico(sessao, contato) + novas)


def apagar_historico(sessao: str, contato: str) -> bool:
    """Apaga a conversa do contato (histórico e pausa). Devolve False se não havia nada."""
    existia = existe_historico(sessao, contato) or caminho_pausa(sessao, contato).exists()
    _caminho(sessao, contato).unlink(missing_ok=True)
    caminho_pausa(sessao, contato).unlink(missing_ok=True)
    return existia
