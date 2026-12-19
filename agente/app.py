"""API do agente — é o que a esteira publica no Azure Web Apps (staging e produção).

    uvicorn app:app --reload            (de dentro de agente/)

GET  /          front: formulário simples para conversar com o agente
GET  /saude     health check: ambiente, commit, versão da config GitOps, modelo e flags (smoke test)
POST /chamado   {"texto": "...", "categoria": "<opcional>"} → {"resposta", "categoria", ...metadados}

A configuração de cada ambiente vem de gitops/<ambiente>/agents.yaml (ver configuracao.py).
"""

import json
import os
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
    }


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
        resultado = atender.atender(
            dados.texto, dados.categoria, mostrar_politica=configuracao.flag(CONFIG, "mostrar_politica")
        )
    except ValueError as erro:  # texto vazio ou categoria inválida: erro do cliente, não do servidor
        raise HTTPException(status_code=422, detail=str(erro)) from erro
    return {**resultado, "modo": "agente", **metadados()}
