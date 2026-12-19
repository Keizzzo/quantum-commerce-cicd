# Imagem da API do agente (FastAPI). É o artefato que a etapa 4 (build) da esteira constrói e testa.
# Serve também como "provider simulado local": quem corrigir sobe o agente só com Docker.
#
# Build e execução a partir da raiz do repositório:
#   docker build -f agente/Dockerfile -t agente-quantum .
#   docker run --rm -p 8000:8000 -e LLM_PROVEDOR=simulado agente-quantum
#   curl -X POST localhost:8000/chamado -H 'content-type: application/json' -d '{"texto": "meu pedido atrasou"}'
FROM python:3.12-slim

WORKDIR /app
COPY agente/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Só o que roda em produção: código, prompts, políticas e config (nada de testes, golden, gate ou promptfoo)
COPY agente/app.py agente/atender.py agente/atendimento.py agente/configuracao.py agente/llm.py ./
COPY agente/prompts ./prompts
COPY agente/politicas ./politicas
COPY agente/static ./static
# Configuração GitOps dos ambientes (o app escolhe pela variável AMBIENTE)
COPY gitops ./gitops

# COMMIT = qual versão do código está nesta imagem (aparece em /saude); a esteira passa o SHA do commit
ARG COMMIT=local
ENV COMMIT=${COMMIT}

EXPOSE 8000
CMD ["gunicorn", "app:app", "-k", "uvicorn.workers.UvicornWorker", "-b", "0.0.0.0:8000", "-w", "2"]
