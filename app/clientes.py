# Cada sessão do WAHA é um negócio: prompt, planilha e número da equipe.
import json
import logging
from dataclasses import dataclass
from pathlib import Path

from app.ferramentas import existe as ferramenta_existe

log = logging.getLogger(__name__)

RAIZ = Path(__file__).resolve().parent.parent
CAMINHO = RAIZ / "clientes.json"


@dataclass(frozen=True)
class Cliente:
    sessao: str
    prompt: str
    faq_planilha_url: str
    numero_responsavel: str
    ferramentas: tuple[str, ...]


def _carregar() -> dict[str, Cliente]:
    try:
        bruto = json.loads(CAMINHO.read_text(encoding="utf-8"))
    except (OSError, ValueError) as erro:
        log.error("Não consegui ler %s (%s). Nenhuma sessão vai responder.", CAMINHO.name, erro)
        return {}
    if not isinstance(bruto, list):
        log.error("%s precisa ser uma lista de clientes.", CAMINHO.name)
        return {}

    clientes: dict[str, Cliente] = {}
    for item in bruto:
        if not isinstance(item, dict):
            continue
        sessao = str(item.get("sessao") or "").strip()
        caminho_prompt = RAIZ / str(item.get("prompt") or "").strip()
        if not sessao or not caminho_prompt.is_file():
            log.error("Cliente ignorado: sessão %r ou prompt inexistente (%s).", sessao, caminho_prompt)
            continue
        clientes[sessao] = Cliente(
            sessao=sessao,
            prompt=caminho_prompt.read_text(encoding="utf-8"),
            faq_planilha_url=str(item.get("faq_planilha_url") or "").strip(),
            numero_responsavel=str(item.get("numero_responsavel") or "").strip(),
            ferramentas=_ferramentas(sessao, item.get("ferramentas")),
        )
    if not clientes:
        log.error("Nenhum cliente válido em %s.", CAMINHO.name)
    return clientes


def _ferramentas(sessao: str, bruto) -> tuple[str, ...]:
    if bruto is None:
        return ()
    if not isinstance(bruto, list):
        log.error("Ferramentas da sessão %r precisam ser uma lista.", sessao)
        return ()
    validas: list[str] = []
    for item in bruto:
        nome = str(item).strip()
        if ferramenta_existe(nome):
            validas.append(nome)
        else:
            log.error("Ferramenta %r da sessão %r não está registrada.", nome, sessao)
    return tuple(validas)


_clientes = _carregar()


def buscar(sessao: str) -> Cliente | None:
    return _clientes.get(sessao)


def nomes() -> list[str]:
    return list(_clientes)
