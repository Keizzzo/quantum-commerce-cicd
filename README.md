# Quantum Commerce · esteira de CI/CD para um agente de IA

Projeto Integrador da disciplina **Deploy and CI/CD** (FIAP MBA AI Engineering). Uma esteira que mede a qualidade
do agente de atendimento em todo pull request, **barra a versão pior antes do merge** e publica com segurança:
staging primeiro, produção com aprovação humana, configuração por GitOps e rollout canary.

| | |
|---|---|
| **Agente em produção** | https://quantum-agente-prod-95ccca.azurewebsites.net |
| **Agente em staging** | https://quantum-agente-staging-95ccca.azurewebsites.net |
| **Execuções da esteira** | [Actions › Esteira do agente](https://github.com/Keizzzo/quantum-commerce-cicd/actions/workflows/esteira.yml) |
| **Versão rodando** | `GET /saude` em cada ambiente (commit, versão da configuração, prompts e canary) |

## O agente

Dois passos: o **roteador** classifica o chamado em uma de 6 categorias (entrega, devolução, defeito, falsificado,
fraude do vendedor, item proibido) e o **especialista** responde com a política daquela categoria (RAG).
Código em [`agente/`](agente/); os prompts são versionados em [`agente/prompts/`](agente/prompts/).

O risco que a esteira resolve: trocar uma frase do prompt passa no lint, nos testes e no build, e mesmo assim pode
fazer o agente mandar a política errada para quem relata um golpe.

## A esteira ([`esteira.yml`](.github/workflows/esteira.yml))

| Etapa | Ferramenta | Quando | Mediana |
|---|---|---|---|
| 1 · Lint | ruff | PR | 0,2 min |
| 2 · Testes unitários | pytest (provedor simulado, sem rede) | PR | 0,5 min |
| 3 · Testes de dados | pytest: golden dataset, `limites.yaml` e `gitops/` | PR | 0,5 min |
| 4 · Build | Docker (imagem testada) + pacote zip | PR | 0,4 min |
| 5 · Evals | promptfoo + Ollama `qwen2.5:3b` no runner, 36 chamados | PR | 8,3 min |
| 6 · **Agent gate** | [`agent_gate.py`](agente/agent_gate.py) | PR | 0,2 min |
| 7a · Deploy staging + smoke test | Azure Web Apps | merge na `main` | 2,7 min |
| aprovação manual | environment `producao` | | |
| 7b · Deploy produção + smoke test | Azure Web Apps | após aprovação | 2,8 min |

As etapas 1–6 são **obrigatórias para o merge** (ruleset `proteger-main`). O mesmo pacote vai para staging e
produção (*build once, deploy many*).

## Agent gate

O golden dataset ([`agente/golden/`](agente/golden/)) tem 36 chamados anotados, 6 por categoria. O gate mede três
camadas: **roteamento** (classificou certo?), **recuperação** (leu a política certa?) e **resposta** (trouxe o trecho
esperado?), **por categoria**, porque a média esconde regressões.

Reprova (exit code 1) se qualquer categoria e camada:
- ficar abaixo do **piso** ([`limites.yaml`](agente/limites.yaml)): 50% em geral; fraude 83%, item proibido 66%,
  falsificado 100%;
- cair mais de **1 caso** contra a **baseline** ([`baseline.json`](agente/baseline.json): mediana baixa de 4
  execuções da versão estável; a tolerância de 1 caso foi medida rodando a mesma versão 4 vezes).

**Evidência:** no PR #4 uma regra nova no roteador subiu a média de 86% para 89%, mas item proibido caiu para 50%
(piso 66%), e o merge ficou bloqueado. A regressão é reproduzível com
[`demonstrar_regressao.sh`](agente/demonstrar_regressao.sh).

## GitOps ([`gitops/`](gitops/))

Um arquivo por ambiente, `gitops/<ambiente>/agents.yaml`: provedor, decodificação, versão do prompt de cada
sub-agente, flags (incluindo o **kill switch**) e canary.
- O app lê o arquivo ao subir e ele **vence as variáveis de ambiente**: ninguém muda produção pelo portal.
- Segredos nunca entram no arquivo; a etapa 3 barra campos que parecem segredo, valores fora de faixa e prompts
  inexistentes.
- **Promoção é um PR**: staging muda primeiro; levar a produção é outro PR, com aprovação.

Modelo push-based (o merge dispara a esteira). O modelo pull-based do template (Argo CD + Kubernetes) ficou como
referência em [`docs/referencia-template/`](docs/referencia-template/).

## Rollout

`staging (100%) → canary 5% → 25% → 100% ou rollback`, configurado em `rollout.canary` do `agents.yaml`.
- **Sorteio estável:** `sha256(cliente_id) % 100 < percentual`, então o mesmo cliente sempre cai do mesmo lado.
- **Shadow** em fraude do vendedor e item proibido: o cliente recebe a versão estável e a nova roda escondida, só
  para comparação no log.
- **Travas:** sem canary em staging; o canary de produção só usa versões que o gate já avaliou em staging.

**Rollout real (PRs #9 a #12):** a v2 do especialista foi barrada pelo gate (regressão real em item proibido,
confirmada caso a caso); a v3 corrigiu, passou no gate e foi para um canary de 25%; uma segunda amostra mostrou que
ela negava reembolso em pedido atrasado, e foi feito o **rollback** por PR. A versão estável de produção nunca saiu
da v1.

## Documentação

- [`docs/metricas.md`](docs/metricas.md): **livro de métricas** com valores medidos (DORA, duração da esteira,
  métricas do agente), SLOs e alertas.
- [`docs/evidencias/`](docs/evidencias/): prints da esteira, do gate reprovando, do GitOps e do rollout, com um
  índice explicando cada um.
- [`docs/prompts-plano-de-testes.md`](docs/prompts-plano-de-testes.md): prompts usados para gerar o plano de
  testes com IA e o que a revisão mudou.

## Rodar localmente

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest -q                                           # 110 testes, sem rede
ruff check . && ruff format --check .
cd agente && LLM_PROVEDOR=simulado uvicorn app:app --reload   # front em http://localhost:8000
```

## Limitação assumida

Produção usa o provedor **simulado** (respostas por regras, custo zero); o gate avalia com um modelo real
(`qwen2.5:3b`). Trocar por um LLM real é um PR no `gitops/`, seguido de uma nova rodada do gate e da
recalibração da baseline com esse modelo.

---

Base: template [`aie-devops-labs`](https://github.com/guilherme-argentino/aie-devops-labs) da disciplina. Os
roteiros dos laboratórios continuam em [`roteiros/`](roteiros/) e o classificador das aulas 2 e 4 em
[`classificador/`](classificador/).
