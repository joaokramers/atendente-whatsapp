# Foto de cada vinho: a planilha traz o id do arquivo no Google Drive e o programa manda a imagem.
import io
import logging
import re
import unicodedata
from dataclasses import dataclass

import httpx
from PIL import Image
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart

from app.memory import adicionar_ao_historico

log = logging.getLogger(__name__)

_FOTO = re.compile(r"foto:\s*([A-Za-z0-9_-]{10,})")
_DRIVE = re.compile(
    r"drive\.google\.com/(?:file/d/|open\?id=|uc\?(?:[^#]*&)?id=)([A-Za-z0-9_-]{10,})"
)
_PEDIU_FOTO = re.compile(r"\b(foto|fotos|imagem|imagens)\b")


@dataclass(frozen=True)
class Foto:
    categoria: str
    arquivo: str
    palavras: tuple[str, ...]


def id_da_foto(resposta: str) -> str | None:
    """Id do arquivo no Drive, se esta resposta for a foto do vinho."""
    marca = _FOTO.search(resposta or "")
    if marca:
        return marca.group(1)
    link = _DRIVE.search(resposta or "")
    if link:
        return link.group(1)
    return None


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFD", texto.lower())
    sem_acento = "".join(c for c in sem_acento if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", sem_acento).strip()


def _e_uso_interno(linha: dict) -> bool:
    texto = f"{linha.get('categoria', '')} {linha.get('pergunta', '')}".lower()
    return "uso interno" in texto


def fotos_da_faq(linhas: list[dict]) -> list[Foto]:
    """Uma foto por vinho. Linha de kit vira a categoria 'kit <vinho>' para não trocar a garrafa."""
    por_categoria: dict[str, Foto] = {}
    for linha in linhas:
        if _e_uso_interno(linha):
            continue
        arquivo = id_da_foto(linha.get("resposta") or "")
        if not arquivo:
            continue
        categoria = (linha.get("categoria") or "").strip()
        if not categoria:
            continue
        if "kit" in _normalizar(linha.get("pergunta") or "") and not _normalizar(categoria).startswith("kit"):
            categoria = f"kit {categoria}"
        palavras = tuple(_normalizar(categoria).split())
        if palavras:
            por_categoria[categoria] = Foto(categoria=categoria, arquivo=arquivo, palavras=palavras)
    return list(por_categoria.values())


def _palavras_unicas(fotos: list[Foto]) -> set[str]:
    contagem: dict[str, int] = {}
    for foto in fotos:
        for palavra in set(foto.palavras):
            if len(palavra) >= 4:
                contagem[palavra] = contagem.get(palavra, 0) + 1
    return {palavra for palavra, vezes in contagem.items() if vezes == 1}


def _posicao(texto: str, foto: Foto, unicas: set[str]) -> int | None:
    frase = " ".join(foto.palavras)
    indice = texto.find(frase)
    if indice >= 0:
        return indice
    if foto.palavras and all(re.search(rf"\b{re.escape(palavra)}\b", texto) for palavra in foto.palavras):
        primeiro = re.search(rf"\b{re.escape(foto.palavras[0])}\b", texto)
        return primeiro.start() if primeiro else 0
    for palavra in foto.palavras:
        if palavra not in unicas:
            continue
        achou = re.search(rf"\b{re.escape(palavra)}\b", texto)
        if achou:
            return achou.start()
    return None


def sem_marcador(texto: str) -> str:
    """Tira o id da foto do texto que o cliente lê."""
    return _FOTO.sub("", texto)


def nota_de_envio(categoria: str) -> str:
    return f"[foto enviada: {categoria}]"


def texto_das_mensagens(mensagens: list[ModelMessage]) -> str:
    partes: list[str] = []
    for mensagem in mensagens:
        for parte in getattr(mensagem, "parts", []):
            conteudo = getattr(parte, "content", None)
            if isinstance(conteudo, str):
                partes.append(conteudo)
    return "\n".join(partes)


def escolher_fotos(
    fotos: list[Foto],
    texto_resposta: str,
    texto_cliente: str,
    texto_historico: str,
) -> list[Foto]:
    """Vinhos citados nesta troca e que ainda não tiveram foto, no máximo três."""
    texto = _normalizar(f"{texto_resposta}\n{texto_cliente}")
    if not texto or not fotos:
        return []
    pediu_de_novo = _PEDIU_FOTO.search(_normalizar(texto_cliente)) is not None
    unicas = _palavras_unicas(fotos)
    achadas: list[tuple[int, Foto]] = []
    for foto in fotos:
        posicao = _posicao(texto, foto, unicas)
        if posicao is None:
            continue
        if not pediu_de_novo and nota_de_envio(foto.categoria) in texto_historico:
            continue
        achadas.append((posicao, foto))
    achadas.sort(key=lambda item: item[0])
    escolhidas: list[Foto] = []
    for _, foto in achadas:
        palavras = set(foto.palavras)
        if any(palavras < set(outra.palavras) for _, outra in achadas):
            continue
        escolhidas.append(foto)
        if len(escolhidas) == 3:
            break
    return escolhidas


def registrar_envio(sessao: str, contato: str, categoria: str) -> None:
    adicionar_ao_historico(
        sessao,
        contato,
        [ModelResponse(parts=[TextPart(content=nota_de_envio(categoria))])],
    )


def _para_jpeg(conteudo: bytes) -> bytes:
    imagem = Image.open(io.BytesIO(conteudo))
    if imagem.mode != "RGB":
        imagem = imagem.convert("RGB")
    saida = io.BytesIO()
    imagem.save(saida, format="JPEG", quality=85)
    return saida.getvalue()


async def baixar_jpeg(arquivo: str) -> bytes:
    """Baixa a foto pública do Drive e devolve JPEG."""
    url = f"https://drive.google.com/uc?export=download&id={arquivo}&confirm=t"

    async def uma_vez() -> bytes:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            resposta = await client.get(url)
            resposta.raise_for_status()
        conteudo = resposta.content
        if not conteudo or conteudo[:20].lstrip().lower().startswith((b"<!doctype", b"<html")):
            raise ValueError("o Drive devolveu uma página em vez da imagem")
        return _para_jpeg(conteudo)

    try:
        return await uma_vez()
    except Exception:
        log.warning("Download da foto %s falhou. Nova tentativa.", arquivo)
        return await uma_vez()
