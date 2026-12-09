# Envia mensagens e sinais de presença (lido, digitando) pelo WhatsApp via API do WAHA. Peça: canal.
import asyncio
import base64
import logging
import re
from collections import deque

import httpx

from app.config import WAHA_API_KEY, WAHA_URL

log = logging.getLogger(__name__)


# Ids das mensagens que a própria Duda mandou. O WAHA devolve cada uma como evento com fromMe,
# e isso precisa ser distinguido de uma resposta que a equipe digitou no celular.
_ids_enviados: deque[str] = deque(maxlen=1000)


def _guardar_ids(dados) -> None:
    id_ = dados.get("id") if isinstance(dados, dict) else None
    if isinstance(id_, dict):
        candidatos = [id_.get("_serialized"), id_.get("id")]
    else:
        candidatos = [id_]
    for c in candidatos:
        if isinstance(c, str) and c:
            _ids_enviados.append(c)
            _ids_enviados.append(c.rsplit("_", 1)[-1])


def foi_enviada_pela_duda(id_da_mensagem: str) -> bool:
    return bool(id_da_mensagem) and (
        id_da_mensagem in _ids_enviados or id_da_mensagem.rsplit("_", 1)[-1] in _ids_enviados
    )


async def tentar_de_novo(fazer):
    """Roda a chamada ao WAHA. Se falhar, espera 2 s e tenta mais uma vez."""
    try:
        return await fazer()
    except Exception:
        log.warning("Chamada ao WAHA falhou. Nova tentativa em 2 s.")
        await asyncio.sleep(2)
        return await fazer()


async def _post(caminho: str, corpo: dict) -> dict:
    async def uma_vez() -> dict:
        async with httpx.AsyncClient(timeout=30) as client:
            resposta = await client.post(
                f"{WAHA_URL}{caminho}",
                headers={"X-Api-Key": WAHA_API_KEY},
                json=corpo,
            )
            resposta.raise_for_status()
            try:
                return resposta.json()
            except ValueError:
                return {}

    return await tentar_de_novo(uma_vez)


async def enviar_mensagem(chat_id: str, texto: str, sessao: str = "default") -> None:
    dados = await _post("/api/sendText", {"session": sessao, "chatId": chat_id, "text": texto})
    _guardar_ids(dados)


def _nome_da_foto(categoria: str) -> str:
    nome = re.sub(r"[^a-z0-9]+", "-", categoria.lower()).strip("-")
    return nome or "vinho"


async def enviar_imagem(chat_id: str, jpeg: bytes, categoria: str, sessao: str = "default") -> None:
    """Manda a foto da garrafa. O JPEG já vem pronto: o WhatsApp não aceita o webp do Drive."""
    dados = await _post(
        "/api/sendImage",
        {
            "session": sessao,
            "chatId": chat_id,
            "file": {
                "mimetype": "image/jpeg",
                "filename": f"{_nome_da_foto(categoria)}.jpg",
                "data": base64.b64encode(jpeg).decode("ascii"),
            },
        },
    )
    _guardar_ids(dados)


async def marcar_como_lida(chat_id: str, sessao: str = "default") -> None:
    await _post("/api/sendSeen", {"session": sessao, "chatId": chat_id})


async def comecar_digitando(chat_id: str, sessao: str = "default") -> None:
    await _post("/api/startTyping", {"session": sessao, "chatId": chat_id})


async def parar_digitando(chat_id: str, sessao: str = "default") -> None:
    await _post("/api/stopTyping", {"session": sessao, "chatId": chat_id})


async def resolver_chat_id(numero: str, sessao: str = "default") -> str | None:
    """Descobre o id de chat de um número de telefone (pode ser @lid). None se o número não tem WhatsApp.

    Mandar direto pra "numero@c.us" falha com "No LID for user" quando o WhatsApp ainda não
    ligou esse número ao id novo (LID) dele. Perguntar antes resolve a ligação.
    """
    async def uma_vez() -> dict:
        async with httpx.AsyncClient(timeout=30) as client:
            resposta = await client.get(
                f"{WAHA_URL}/api/contacts/check-exists",
                headers={"X-Api-Key": WAHA_API_KEY},
                params={"phone": numero, "session": sessao},
            )
            resposta.raise_for_status()
            return resposta.json()

    dados = await tentar_de_novo(uma_vez)
    return dados.get("chatId") if dados.get("numberExists") else None
