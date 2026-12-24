# Evidências

Prints da esteira, do gate reprovando, do GitOps e do rollout, na ordem em que aconteceram (18 a 22/12/2026).

## Esteira de ponta a ponta

| # | Print | O que mostra |
|---|---|---|
| 1 | [agent gate aprovado](evidencia_1_agent_gate_summary.png) | As etapas 1–6 verdes no primeiro PR da esteira |
| 2 | [smoke test em staging](evidencia_2_smoke_test_summary.png) | Etapa 7a: deploy no Azure e smoke test (saúde, front e um chamado de teste) |
| 3 | [smoke test em produção](evidencia_3_smoke_test_summary_em_ambiente_producao.png) | Etapa 7b: o mesmo pacote publicado em produção |
| 4 | [front em produção](evidencia_4_front_producao.png) | O agente respondendo em produção, com ambiente, commit e modelo visíveis |
| 5 | [front em staging](evidencia_5_front_staging.png) | O mesmo commit em staging |
| 6 | [execução completa e gate](evidencia_6_aprovacao_producao.png) | A esteira inteira verde e a tabela do agent gate por categoria |
| 7 | [aprovação manual](evidencia_7_aprovacao_producao_ao_vivo.png) | Produção esperando aprovação humana (environment `producao`) |

## Gate reprovando (PR #4)

| # | Print | O que mostra |
|---|---|---|
| 8 | [gate reprovado](evidencia_8_gate_reprovado.png) | A média subiu para 89%, mas item proibido caiu para 50% (piso 66%): etapa 6 falha |
| 9 | [merge bloqueado](evidencia_9_merge_bloqueado.png) | O check obrigatório falhou e o botão de merge ficou desabilitado |

## GitOps

| # | Print | O que mostra |
|---|---|---|
| 10 | [staging × produção](evidencia_10_gitops_comparacao_staging_producao_flag_consulta_politica.png) | A flag `mostrar_politica` ligada só em staging: cada ambiente segue o seu arquivo |
| 11 | [PR de promoção](evidencia_11_pr_promocao_diff.png) | Promover para produção é um PR que muda `gitops/prod/agents.yaml` (PR #7) |
| 12 | [produção promovida](evidencia_12_producao_com_flag_promovida.png) | Depois do merge, os dois ambientes com a mesma configuração |

## Rollout: v2 barrada, v3 em canary e rollback

| # | Print | O que mostra |
|---|---|---|
| 13 | [gate avaliando a v2](evidencia_13_gate_avaliando_v2.png) | PR #9: a v2 do especialista passa no gate (depois se viu que foi por sorte) |
| 14 | [staging com a v2](evidencia_14_staging_v2.png) | Staging com `especialista-v2` |
| 15 | [produção com a v1](evidencia_15_producao_v1.png) | Produção continua na v1 enquanto staging testa a v2 |
| 16 | [gate barra a v2](evidencia_16_gate_barra_canary_v2.png) | PR #10: o canary da v2 é reprovado (item proibido 33% < piso 50%); regressão real, confirmada caso a caso |
| 17 | [gate aprova a v3](evidencia_17_gate_aprova_v3.png) | PR #11: a v3 corrige a regressão e passa (resposta 86% contra 81% da baseline) |
| 18 | [cliente no canary](evidencia_18_canary_cliente_na_v3.png) | Canary de 25% em produção: o cliente `cli-0` recebe a v3 |
| 19 | [cliente fora do canary](evidencia_19_cliente_fora_do_canary.png) | A mesma pergunta: o cliente `cli-1` recebe a versão estável (v1) |
| 20 | [shadow em fraude](evidencia_20_shadow_fraude.png) | Suspeita de fraude: até o cliente do canary recebe a estável; a v3 só roda em shadow |
| 21 | [rollback](evidencia_21_rollback.png) | PR #12: canary desligado, produção na v1 com a config `2026-12-22.2` |
