"""API do agente — é o que a esteira publica no Azure Web Apps (staging e produção).

    uvicorn app:app --reload            (de dentro de agente/)

GET  /          front: formulário simples para conversar com o agente
GET  /saude     health check: ambiente, commit, versão da config GitOps, modelo, flags e canary
POST /chamado   {"texto", "categoria"?, "cliente_id"?} → {"resposta", "categoria", "versao", ...metadados}

A configuração de cada ambiente vem de gitops/<ambiente>/agents.yaml (ver configuracao.py).

Canary (rollout.canary no agents.yaml): uma fatia dos clientes (percentual) recebe as versões novas
dos prompts. O sorteio usa o cliente_id, então a mesma pessoa fica sempre do mesmo lado. Nas
categorias de risco (categorias_shadow) a versão nova roda em SHADOW: o cliente recebe a resposta
da versão estável e a nova só vai para o log, para comparação.
"""

import json
import os
import time
from pathlib import Path

import configuracao

# GitOps: a configuração do ambiente precisa estar aplicada ANTES de importar o agente, porque
# llm.py e atendimento.py leem provedor, modelo e versão do prompt no momento do import.
CONFIG = configuracao.aplicar()

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import atender  # noqa: E402
import atendimento  # noqa: E402
import llm  # noqa: E402

PASTA = Path(__file__).parent
MENSAGEM_HUMANO = (
    "Recebemos seu chamado. No momento ele será tratado por um atendente humano, "
    "que vai responder em breve pelo seu e-mail cadastrado."
)
app = FastAPI(title="Atendimento Quantum Commerce")


class Chamado(BaseModel):
    texto: str
    categoria: str | None = None
    cliente_id: str | None = None  # gerado pelo front; mantém o cliente sempre na mesma versão (canary)


def commit() -> str:
    """Qual versão do código está no ar.

    A esteira grava versao.json no pacote do Azure; na imagem Docker vem da variável COMMIT.
    """
    if valor := os.environ.get("COMMIT"):
        return valor
    arquivo = PASTA / "versao.json"
    return json.loads(arquivo.read_text())["commit"] if arquivo.exists() else "local"


def metadados() -> dict:
    return {
        "ambiente": os.environ.get("AMBIENTE", "local"),
        "commit": commit(),
        "config_versao": CONFIG.get("versao_config", "sem-gitops"),
        "prompt_versao": atendimento.PROMPT_VERSAO,
        "modelo": f"{llm.PROVEDOR}:{llm.MODELO}",
        "flags": CONFIG.get("flags", {}),
        "canary": resumo_canary(),
    }


def resumo_canary() -> dict | None:
    bloco = configuracao.canary(CONFIG)
    if not bloco:
        return None
    return {"percentual": bloco["percentual"], "versao_nova": atendimento.descrever(versoes_canary(bloco))}


def versoes_canary(bloco: dict) -> dict:
    return {**atendimento.VERSOES_PADRAO, **bloco["subagentes"]}


def registrar(evento: str, **dados) -> None:
    """Uma linha JSON no log do app (no Azure: Log stream / App Service logs)."""
    print(
        json.dumps(
            {"evento": evento, "quando": time.strftime("%Y-%m-%dT%H:%M:%S"), **dados}, ensure_ascii=False
        ),
        flush=True,
    )


def responder(dados: Chamado) -> dict:
    """Decide QUAL versão do agente atende este chamado (estável, canary ou canary em shadow)."""
    mostrar = configuracao.flag(CONFIG, "mostrar_politica")
    estavel_desc = atendimento.PROMPT_VERSAO
    bloco = configuracao.canary(CONFIG)
    if not bloco or not configuracao.no_canary(dados.cliente_id, bloco["percentual"]):
        resultado = atender.atender(dados.texto, dados.categoria, mostrar)
        return {**resultado, "versao": "estavel", "prompt_versao": estavel_desc}

    novas = versoes_canary(bloco)
    estavel = atender.atender(dados.texto, dados.categoria, mostrar)
    if estavel["categoria"] in bloco["categorias_shadow"]:
        # Categoria de risco: o cliente recebe a estável; a nova roda "às escondidas" só para comparação
        try:
            nova = atender.atender(dados.texto, dados.categoria, mostrar, versoes=novas)
            registrar(
                "shadow",
                categoria_estavel=estavel["categoria"],
                categoria_nova=nova["categoria"],
                concordam=estavel["categoria"] == nova["categoria"],
                versao_nova=atendimento.descrever(novas),
            )
        except Exception as erro:  # a versão em shadow nunca pode derrubar o atendimento real
            registrar("shadow_erro", erro=f"{type(erro).__name__}: {erro}")
        return {**estavel, "versao": "estavel (canary em shadow)", "prompt_versao": estavel_desc}

    resultado = atender.atender(dados.texto, dados.categoria, mostrar, versoes=novas)
    registrar("canary", categoria=resultado["categoria"], versao_nova=atendimento.descrever(novas))
    return {**resultado, "versao": "canary", "prompt_versao": atendimento.descrever(novas)}


@app.get("/", include_in_schema=False)
def front() -> FileResponse:
    return FileResponse(PASTA / "static" / "index.html")


@app.get("/saude")
def saude() -> dict:
    return {"status": "ok", **metadados()}


@app.post("/chamado")
def chamado(dados: Chamado) -> dict:
    try:
        if configuracao.flag(CONFIG, "kill_switch"):
            # Botão de emergência: a IA fica desligada e nada é enviado ao LLM.
            if not atender.sanitizar(dados.texto):
                raise ValueError("o texto do chamado está vazio")
            categoria = atender.validar_categoria(dados.categoria) or "nao_classificado"
            return {"resposta": MENSAGEM_HUMANO, "categoria": categoria, "modo": "humano", **metadados()}
        resultado = responder(dados)
    except ValueError as erro:  # texto vazio ou categoria inválida: erro do cliente, não do servidor
        raise HTTPException(status_code=422, detail=str(erro)) from erro
    return {**metadados(), **resultado, "modo": "agente"}
