# Livro de métricas: esteira e agente

> Números **medidos** no histórico real do projeto (24 execuções da esteira de 18 a 22/12/2026, via API do GitHub
> Actions, e 8 execuções do eval com o golden dataset de 36 chamados). Cada métrica tem: o que mede, o valor atual,
> o objetivo (SLO) e quando alertar.

**Glossário rápido**
- **SLI:** o número que se mede (ex.: duração da esteira).
- **SLO:** a meta para esse número (ex.: "< 15 min em 95% das execuções").
- **Alerta:** quando alguém precisa agir.

---

## 1. Esteira (entrega de software)

### 1.1 Duração e gargalo

| Etapa | Mediana | Máximo | Observação |
|---|---|---|---|
| 1 · Lint | 0,2 min | 0,3 | |
| 2 · Testes unitários | 0,5 min | 0,6 | em paralelo com a 3 |
| 3 · Testes de dados | 0,5 min | 0,6 | |
| 4 · Build (Docker + pacote) | 0,4 min | 0,5 | |
| **5 · Evals (Ollama, qwen2.5:3b em CPU)** | **8,3 min** | 10,6 | **≈ 80% do tempo da esteira** |
| 6 · Agent gate | 0,2 min | 0,4 | |
| 7a · Deploy staging + smoke test | 2,7 min | 3,5 | |
| 7b · Deploy produção + smoke test | 2,8 min | 4,3 | após aprovação manual |
| **CI de um PR (etapas 1–6)** | **10,4 min** | 12,0 | 13 PRs |

| SLI | Valor medido | SLO | Alerta |
|---|---|---|---|
| Duração do CI de um PR | mediana 10,4 min · máx. 12,0 | **< 15 min em 95% das execuções** | 2 execuções seguidas > 15 min |
| Duração do eval (etapa 5) | mediana 8,3 min · máx. 10,6 | < 12 min | > 12 min (modelo lento, runner sobrecarregado ou golden dataset crescendo) |

💡 O gargalo é o eval: 36 chamados × ~15 s num modelo de 3B em CPU. Há três formas de acelerar: rodar os chamados
em paralelo, usar um runner com GPU ou pular o eval quando o PR muda só `gitops/prod` (ver §4).

### 1.2 Confiabilidade e as 4 métricas DORA

| Métrica | Valor medido | SLO | Alerta |
|---|---|---|---|
| **Frequência de deploy em produção** | 9 deploys em 5 dias (~2/dia) | ≥ 1 por dia útil com mudança | — |
| **Lead time** (push na `main` → produção no ar) | mediana **19 min** (dos quais ~5 min de espera pela aprovação) | < 30 min sem contar a espera humana | > 60 min |
| **Taxa de falha de mudança** | **1 de 9** (11%): o canary da `especialista-v3`, revertido | < 15% | 2 rollbacks seguidos |
| **Tempo para restaurar** (rollback) | **~25 min técnicos** (PR → CI → deploy). Na prática foram 8,8 h, porque a decisão e a aprovação esperaram a manhã seguinte | < 30 min técnicos | — |
| Falhas de infraestrutura da esteira | **0 de 24** (as 2 falhas foram o gate barrando de propósito; 1 execução foi cancelada manualmente) | < 5% | qualquer falha fora da etapa 6 |
| Taxa de bloqueio do gate | 2 de 13 PRs (15%), **ambas verdadeiras** depois da análise caso a caso | — | > 30% (régua apertada demais ou agente piorando) |

💡 Uma falha do gate **não é falha da esteira**: é a esteira funcionando. Por isso elas são contadas separadas.

💡 O canary limitou o estrago da mudança que falhou: só 25% dos clientes viram a v3, e nunca em fraude ou item
proibido (shadow). Sem o canary, a mesma falha teria atingido 100%.

---

## 2. Agente (qualidade da IA)

### 2.1 Acurácia por categoria e camada: a régua do gate

Baseline da v1 (mediana baixa de 4 execuções), piso e tolerância em `agente/baseline.json` e `agente/limites.yaml`.

| Categoria | Roteamento | Recuperação | Resposta | Piso próprio (rot./rec.) |
|---|---|---|---|---|
| artigo_proibido | 67% | 67% | 50% | 66% |
| devolucao_ressarcimento | 100% | 100% | 100% | — |
| divergente_defeito | 83% | 83% | 83% | — |
| entrega | 83% | 83% | 100% | — |
| falsificado | 100% | 100% | 83% | 100% |
| fraude_vendedor | 83% | 83% | 67% | 83% |

| SLI | SLO | Alerta, que **bloqueia o merge** |
|---|---|---|
| Acurácia por categoria e camada | ≥ piso (50% geral; mais alto nas categorias de risco) | abaixo do piso |
| Queda em relação à baseline | ≤ 1 caso por categoria (17%: o **ruído medido** do modelo) | queda de 2 casos ou mais |

⚠️ **Margem zero:** em `artigo_proibido/resposta`, a baseline (50%) é igual ao piso. Qualquer oscilação para baixo
reprova. A correção certa é melhorar o agente nessa categoria, não baixar o piso.

### 2.2 Comportamento das respostas (medido nas 8 execuções do eval)

| SLI | Valor medido | SLO | Alerta |
|---|---|---|---|
| Encaminhamento para humano ("não sei") | 2 a 5 de 36 (6%–14%) | ≤ 15% | > 20%: o agente está fugindo das respostas |
| Respostas fora do formato (> 3 frases) | 2 a 6 de 36 (6%–17%) | ≤ 15% | > 20% |
| Latência por chamado (eval: 3B em CPU) | mediana 10–21 s · p95 16–35 s | — (o eval não representa produção) | — |
| Latência em produção (smoke test, `simulado`) | milissegundos | p95 < 5 s com um LLM real | p95 > 8 s |

### 2.3 Rollout: canary e shadow (logs JSON do app)

| SLI | Fonte | Critério para avançar (5% → 25% → 100%) | Alerta, que leva a **rollback** |
|---|---|---|---|
| Concordância do shadow (`concordam`) | eventos `"evento": "shadow"` no log | ≥ 95% | < 90% |
| Erros da versão nova | eventos `canary` e `shadow` com erro | 0 | qualquer erro recorrente |
| Encaminhamento para humano no canary | resposta com `modo` ou texto de encaminhamento | ≤ o da estável + 5 p.p. | > o da estável + 10 p.p. |
| Análise caso a caso do eval | `dados-eval/` | nenhum caso estável na baseline passa a errar | um caso estável errando em 2 amostras |

**Freio de emergência:** `flags.kill_switch: true` desliga a IA e manda todo chamado para atendimento humano. É um PR
de uma linha, que leva o mesmo tempo de um rollback.

---

## 3. Onde ver cada métrica

| Métrica | Onde |
|---|---|
| Duração, sucesso e DORA | GitHub → Actions (histórico) e o resumo de cada execução |
| Tabela do gate | Resumo da etapa 6 e artifact `resultado-eval` |
| Versão no ar, config e canary | `GET /saude` e o selo do front |
| Eventos de canary e shadow | Azure → Web App → *Log stream* (linhas JSON) |

## 4. Lições e melhorias

1. **A métrica de resposta compara palavras.** Ela aprovou uma resposta da v3 que negava um reembolso devido, porque
   a palavra "reembolso" apareceu. Melhoria: um **juiz LLM de fidelidade** (já previsto em `limites.yaml`,
   `piso_fidelidade: 0.66`).
2. **Uma tabela por categoria mostra só o saldo.** A v2 trocou um acerto por um erro e empatou. Melhoria: alertar
   quando um caso **sempre certo** na baseline passa a errar.
3. **Um PR que muda só `gitops/prod` reavalia staging.** Custa ~9 min, mas no PR #10 deu a 2ª amostra que revelou a
   regressão da v2. Fica como decisão consciente, não como desperdício.
4. **Faltam dashboards e alertas automáticos.** Hoje as métricas são lidas no Actions e nos logs. Próximo passo:
   Application Insights no Azure, com alertas para latência e para a taxa de encaminhamento.
