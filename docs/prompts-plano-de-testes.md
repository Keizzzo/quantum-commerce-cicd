# Prompts usados para gerar o plano de testes

O enunciado pede: *"Devem ser realizados testes unitários e de eval. Utilize a IA para gerar esse plano.
Apresente os prompts utilizados."*

**Ferramenta:** Claude Code (modelo Claude Opus 5.5), com acesso ao repositório.
**Regra adotada:** a IA propõe, a pessoa revisa. Todo teste gerado foi lido, executado localmente e só então
entrou na esteira. A coluna "Ajustes" registra o que a revisão mudou.

| # | Prompt | Gerou | Etapa da esteira |
|---|---|---|---|
| 1 | Testes unitários do contrato `atender()` | `agente/atender.py`, `agente/tests/test_atender.py` | 2 · Testes unitários |
| 2 | Testes de dados do golden dataset | `agente/tests/test_golden.py` | 3 · Testes de dados |
| 3 | Plano de avaliação e agent gate | (Etapa D — calibração dos pisos e regressão deliberada) | 5 · Evals e 6 · Agent gate |

---

## Prompt 1 — Testes unitários de código

> Atue como um Engenheiro de Testes de Software especialista em Python/Pytest. Crie uma suíte de testes
> unitários para a função `atender(texto, categoria)` em `agente/tests/test_atender.py`. Os testes devem
> validar: (1) remoção de tags HTML, emojis e caracteres especiais na sanitização da entrada; (2) tratamento
> de strings nulas/vazias; (3) validação de categorias válidas e inválidas; (4) validação do contrato do
> dicionário retornado `{"resposta": str, "categoria": str}`. Forneça o código Pytest completo e limpo.
> Os testes não podem chamar um LLM de verdade: use o provedor `simulado` de `agente/llm.py`.

**Ajustes da revisão:**
- "Caracteres especiais" foi interpretado como **emojis e caracteres de controle/invisíveis**, não como
  pontuação: remover `R$`, `,` ou acentos estragaria o chamado. Foi criado um teste que garante isso
  (`test_mantem_acentos_e_simbolos_de_dinheiro`).
- Acrescentado o limite de tamanho (2.000 caracteres), que reduz custo e prompt injection por volume.
- Acrescentado um teste de que o LLM recebe o texto **já limpo** (`test_o_llm_recebe_o_texto_ja_limpo`).
- Categoria vazia passou a significar "o roteador decide", mantendo o agente útil quando o classificador
  não mandar categoria.

**Resultado:** 31 casos, todos passando, sem rede, em menos de 1 segundo.

---

## Prompt 2 — Testes de dados (golden dataset)

> Atue como um Engenheiro de Dados/MLOps. O agent gate da Quantum Commerce usa o golden dataset
> `agente/golden/chamados.csv` (colunas `chamado, categoria, documento, trecho`) e os critérios em
> `agente/limites.yaml`. Escreva testes Pytest em `agente/tests/test_golden.py` que garantam que essa
> "prova" é confiável antes de rodar o eval: colunas exatas, nenhum campo vazio, só as 6 categorias
> oficiais, número mínimo de casos por categoria, documentos de referência existentes em
> `agente/politicas/`, o trecho anotado presente de fato na política, sem chamados duplicados e limites do
> gate coerentes (pisos entre 0 e 1). As mensagens de erro devem apontar a linha ou o valor problemático.

**Ajustes da revisão:**
- Mínimo de **5 casos por categoria**: com menos, um único erro derruba ~20 p.p. e o gate vira loteria.
- A comparação do trecho com a política ignora acentos, maiúsculas e espaços (o CSV e o Markdown
  podem divergir só na formatação).

**Resultado:** 11 casos, todos passando. O teste "trecho está na política" é o mais valioso: se alguém
editar uma política e o fato anotado sumir, a esteira avisa antes de o gate culpar o agente.

---

## Prompt 3 — Testes de avaliação (evals e agent gate)

> Atue como um Engenheiro de MLOps/LLMOps. Elabore o plano de avaliação automatizada e a lógica do
> `agent_gate.py` para o multiagente da Quantum Commerce. O plano deve utilizar o dataset
> `agente/golden/chamados.csv` e calcular a acurácia por categoria individual contra os limiares em
> `limites.yaml`. Se qualquer categoria ficar abaixo do seu piso — mesmo que a média geral melhore —
> o script deve retornar exit code 1 e barrar o merge do PR no GitHub Actions.

> Antes de fixar os limiares, meça o ruído: com várias execuções do MESMO agente, calcule quanto cada
> categoria oscila e gere a baseline a partir delas. Pisos podem ser mais altos nas categorias de risco
> (fraude e item proibido). Escreva os testes Pytest do gate (sem LLM) e um script que demonstre uma
> regressão real sendo barrada.

**Ajustes da revisão:**
- **Medir antes de definir.** Comparamos 4 execuções do agente sem mudança (PRs #1 e #2 e os dois
  merges). Roteamento e recuperação quase não variam; a resposta oscila **no máximo 1 caso** por
  categoria — mesmo com `temperature=0`. Daí a tolerância de **1 caso (0,17)**, no lugar dos 2 casos
  (0,34) do template, que deixariam passar uma queda real de 2 casos em fraude.
- **Baseline calibrada, não escolhida à mão:** `agent_gate.py --calibrar` grava a **mediana inferior**
  das execuções (um valor que o agente de fato atingiu; não premia a execução de sorte).
- **Piso por categoria de risco** (`piso_por_categoria`): `fraude_vendedor`, `artigo_proibido` e
  `falsificado` têm o roteamento e a recuperação travados no nível medido. A camada de resposta
  ficou no piso geral (50%): subir agora reprovaria o agente atual por ruído — dívida declarada.
- Teste de segurança: **o agente atual passa na própria régua** (senão o gate travaria todo PR).
- Demonstração: `agente/demonstrar_regressao.sh` cria um PR com uma mudança "inocente" no prompt do
  roteador que melhora casos que sempre falhavam, mas tenta desviar golpes de Pix/transferência para
  devolução. **Resultado real (PR #4):** o modelo resistiu à armadilha de fraude, mas a mudança quebrou
  `artigo_proibido` ("remédio controlado sem receita" → fraude; "filhote de papagaio" → falsificado)
  enquanto a média subia de 86% para 89%. O gate reprovou pelo piso de risco e o merge foi bloqueado.

**Resultado:** 11 testes do gate passando; as 4 execuções reais reavaliadas com a régua nova continuam
aprovadas. Achado do eval: alguns casos falham **sempre** (ex.: "Como faço para denunciar um anúncio
irregular?") — é fraqueza real do agente, não ruído, e `artigo_proibido` é a categoria mais fraca.
