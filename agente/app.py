"""API do agente — é o que a esteira publica no Azure Web Apps (staging e produção).

    uvicorn app:app --reload            (de dentro de agente/)

GET  /          front: formulário simples para conversar com o agente
GET  /saude     health check: ambiente, commit no ar, versão do prompt e modelo (usado pelo smoke test)
POST /chamado   {"texto": "...", "categoria": "<opcional>"} → {"resposta", "categoria", ...metadados}
"""

import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import atender
import atendimento
import llm

PASTA = Path(__file__).parent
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
        "prompt_versao": atendimento.PROMPT_VERSAO,
        "modelo": f"{llm.PROVEDOR}:{llm.MODELO}",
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
        resultado = atender.atender(dados.texto, dados.categoria)
    except ValueError as erro:  # texto vazio ou categoria inválida: erro do cliente, não do servidor
        raise HTTPException(status_code=422, detail=str(erro)) from erro
    return {**resultado, **metadados()}
