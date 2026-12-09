# Baixa a FAQ da planilha do Google Planilhas e entrega pronta pro agente. Peça: código.
import csv
import io
import logging
import re
import threading
import time
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

CACHE_SEGUNDOS = 60
COLUNAS = ("categoria", "pergunta", "resposta")
PASTA_DOCUMENTOS = Path(__file__).resolve().parent.parent / "documentos"

_trava = threading.Lock()
_caches: dict[str, dict] = {}  # sessão -> {"quando", "linhas", "url"}


def _ler_linhas(conteudo_csv: str) -> list[dict] | None:
    """Devolve as linhas da FAQ, ou None se o CSV não tiver as colunas esperadas."""
    leitor = csv.DictReader(io.StringIO(conteudo_csv))
    colunas = {(c or "").strip().lower() for c in (leitor.fieldnames or [])}
    if not set(COLUNAS) <= colunas:
        return None
    linhas = []
    for bruta in leitor:
        linha = {(k or "").strip().lower(): (v or "").strip() for k, v in bruta.items()}
        if linha.get("pergunta") or linha.get("resposta"):
            linhas.append({c: linha.get(c, "") for c in COLUNAS})
    return linhas


def _baixar_csv(url: str) -> str:
    resposta = httpx.get(url, timeout=10, follow_redirects=True)
    resposta.raise_for_status()
    return resposta.content.decode("utf-8-sig")


def _copia_local(sessao: str) -> Path:
    nome = re.sub(r"[^\w.@-]", "_", sessao)
    return PASTA_DOCUMENTOS / nome / "faq.csv"


def _ler_copia_local(sessao: str) -> list[dict] | None:
    caminho = _copia_local(sessao)
    if not caminho.exists():
        return None
    return _ler_linhas(caminho.read_text(encoding="utf-8-sig"))


def _carregar(sessao: str, url: str) -> list[dict] | None:
    if url:
        try:
            conteudo = _baixar_csv(url)
            linhas = _ler_linhas(conteudo)
            if linhas is not None:
                caminho = _copia_local(sessao)
                caminho.parent.mkdir(parents=True, exist_ok=True)
                caminho.write_text(conteudo, encoding="utf-8")
                return linhas
            log.warning(
                "A planilha da FAQ de %s veio sem as colunas %s (link errado ou planilha fechada?). "
                "Usando a última versão boa.",
                sessao,
                ", ".join(COLUNAS),
            )
        except Exception as erro:
            log.warning("Não consegui baixar a FAQ de %s (%s). Usando a última versão boa.", sessao, erro)
    else:
        log.warning("A sessão %s não tem planilha. Usando a última versão boa.", sessao)

    with _trava:
        linhas = _caches.get(sessao, {}).get("linhas")
    if linhas is not None:
        return linhas
    return _ler_copia_local(sessao)


def carregar_faq(sessao: str, url: str) -> list[dict] | None:
    """FAQ desta sessão. Com a FAQ já na memória, nunca espera o download: devolve a que tem e,
    quando o cache vence (60 s), baixa a nova em segundo plano. Só a primeira vez, sem FAQ nenhuma
    na memória, espera o download (ou usa a cópia em documentos/)."""
    with _trava:
        cache = _caches.setdefault(sessao, {"quando": None, "linhas": None, "url": url})
        cache["url"] = url
        vencido = cache["quando"] is None or time.monotonic() - cache["quando"] >= CACHE_SEGUNDOS
        if not vencido:
            return cache["linhas"]
        if cache["linhas"] is not None:
            cache["quando"] = time.monotonic()
            threading.Thread(
                target=_atualizar_em_segundo_plano, args=(sessao, url), daemon=True
            ).start()
            return cache["linhas"]
    linhas = _carregar(sessao, url)  # primeira vez: não tem o que devolver, então espera
    with _trava:
        cache = _caches.setdefault(sessao, {"quando": None, "linhas": None, "url": url})
        cache["quando"] = time.monotonic()  # mesmo se falhar: só tenta de novo em 60 segundos
        if linhas is not None:
            cache["linhas"] = linhas
        return cache["linhas"] if linhas is None else linhas


def _atualizar_em_segundo_plano(sessao: str, url: str) -> None:
    linhas = _carregar(sessao, url)  # a rede roda sem segurar a trava: as respostas não esperam por ela
    with _trava:
        if linhas is not None:
            _caches.setdefault(sessao, {"quando": None, "linhas": None, "url": url})["linhas"] = linhas


def texto_da_faq(sessao: str, url: str) -> str:
    """A FAQ em texto, agrupada por categoria. Vazio se não houver FAQ nenhuma."""
    from app.fotos import id_da_foto

    linhas = carregar_faq(sessao, url)
    if not linhas:
        return ""
    por_categoria: dict[str, list[dict]] = {}
    for linha in linhas:
        por_categoria.setdefault(linha["categoria"] or "geral", []).append(linha)

    blocos = []
    for categoria, itens in por_categoria.items():
        visiveis = [i for i in itens if not id_da_foto(i["resposta"])]
        if not visiveis:
            continue
        corpo = "\n".join(f"P: {i['pergunta']}\nR: {i['resposta']}" for i in visiveis)
        blocos.append(f"[{categoria}]\n{corpo}")
    return "\n\n".join(blocos)
