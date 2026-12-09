# Chat de teste no terminal para conversar com o agente sem WhatsApp. Peça: código.
import asyncio
import os

from dotenv import load_dotenv

load_dotenv()
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from app.agent import agent  # noqa: E402
from app.clientes import buscar, nomes  # noqa: E402
from app.faq import carregar_faq  # noqa: E402
from app.ferramentas import toolset_do_cliente  # noqa: E402
from app.fotos import (  # noqa: E402
    baixar_jpeg,
    escolher_fotos,
    fotos_da_faq,
    registrar_envio,
    sem_marcador,
    texto_das_mensagens,
)
from app.ritmo import MENSAGEM_REINICIADO, dividir_mensagens, e_comando_reiniciar  # noqa: E402
from app.humano import (  # noqa: E402
    MENSAGEM_DE_VOLTA,
    Contexto,
    anexar_mensagem_do_cliente,
    e_joinha,
    pausa_ativa,
    processar_joinha_da_equipe,
    processar_mensagem_da_equipe,
    registrar_volta,
    retomar,
)
from app.memory import apagar_historico, pegar_historico, salvar_historico  # noqa: E402

disponiveis = nomes()
if not disponiveis:
    raise SystemExit("Nenhum cliente em clientes.json. Nada para testar.")

sessao = disponiveis[0]
contato = "pedro"
print(f"Negócio: {sessao}. Falando como: {contato}")
print("Troque o negócio com /cliente nome-da-sessao")


def _contexto() -> Contexto:
    cliente = buscar(sessao)
    if cliente is None:
        raise SystemExit(f"A sessão {sessao} sumiu de clientes.json.")
    return Contexto(
        contato=contato,
        sessao=sessao,
        prompt=cliente.prompt,
        faq_planilha_url=cliente.faq_planilha_url,
        numero_responsavel=cliente.numero_responsavel,
        terminal=True,
    )


def _avisar_fotos(texto_cliente: str, texto_resposta: str) -> None:
    cliente = buscar(sessao)
    if cliente is None:
        return
    linhas = carregar_faq(sessao, cliente.faq_planilha_url) or []
    fotos = escolher_fotos(
        fotos_da_faq(linhas),
        texto_resposta,
        texto_cliente,
        texto_das_mensagens(pegar_historico(sessao, contato)),
    )
    for foto in fotos:
        try:
            asyncio.run(baixar_jpeg(foto.arquivo))
        except Exception:
            print(f"[foto: {foto.categoria} — não consegui baixar do Drive]")
            continue
        registrar_envio(sessao, contato, foto.categoria)
        print(f"[foto: {foto.categoria} — sairia no WhatsApp]")


def _toolsets_do_chat():
    cliente = buscar(sessao)
    if cliente is None:
        return None
    toolset = toolset_do_cliente(cliente.ferramentas)
    return [toolset] if toolset is not None else None


while True:
    try:
        mensagem = input(f"{sessao}/{contato}: ").strip()
    except (KeyboardInterrupt, EOFError):
        print()
        break
    if mensagem.lower() == "sair":
        break
    if e_comando_reiniciar(mensagem):
        apagar_historico(sessao, contato)
        print(f"Agente: {MENSAGEM_REINICIADO}")
        continue
    if mensagem.startswith("/contato"):
        novo = mensagem.removeprefix("/contato").strip()
        if novo:
            contato = novo
            print(f"Agora você está falando como: {contato}")
        else:
            print("Use: /contato nome")
        continue
    if mensagem.startswith("/cliente"):
        novo = mensagem.removeprefix("/cliente").strip()
        if novo in nomes():
            sessao = novo
            print(f"Agora o negócio é: {sessao}")
        else:
            print("Use: /cliente " + " | ".join(nomes()))
        continue
    if mensagem.lower() == "/retomar":
        print("[Duda de volta neste contato]" if retomar(sessao, contato) else "[este contato não estava pausado]")
        continue
    if mensagem.startswith("/equipe"):
        texto_da_equipe = mensagem.removeprefix("/equipe").strip()
        if not texto_da_equipe:
            print("Use: /equipe texto  (ou /equipe 👍 pra devolver a conversa pra Duda)")
        elif e_joinha(texto_da_equipe):
            if processar_joinha_da_equipe(sessao, contato) == "voltou":
                registrar_volta(sessao, contato)
                print(f"[👍: o robô voltou e avisou o cliente]\n{MENSAGEM_DE_VOLTA}")
            else:
                print("[👍: este contato não estava pausado]")
        else:
            print({
                "registrada": "[mensagem da equipe salva no histórico; a Duda ficou pausada neste contato]",
                "ignorada": "[ignorada: este contato nunca falou com a Duda, então não vira histórico]",
            }[processar_mensagem_da_equipe(sessao, contato, texto_da_equipe)])
        continue
    if pausa_ativa(sessao, contato):
        anexar_mensagem_do_cliente(sessao, contato, mensagem)
        print("[Duda pausada neste contato: a equipe responde. Mensagem salva no histórico. /retomar traz a Duda de volta]")
        continue
    try:
        resposta = agent.run_sync(
            mensagem,
            message_history=pegar_historico(sessao, contato),
            deps=_contexto(),
            toolsets=_toolsets_do_chat(),
        )
    except KeyboardInterrupt:
        print("\n[interrompido. Manda a mensagem de novo ou digita sair.]")
        continue
    except Exception as erro:
        print(f"[erro ao falar com o modelo: {type(erro).__name__}. Manda a mensagem de novo.]")
        continue
    salvar_historico(sessao, contato, resposta.all_messages())
    for parte in dividir_mensagens(sem_marcador(resposta.output)):
        print(f"Agente: {parte}")
    _avisar_fotos(mensagem, resposta.output)
    uso = resposta.usage
    print(f"[tokens: {uso.input_tokens} de entrada, {uso.output_tokens} de saída]")
