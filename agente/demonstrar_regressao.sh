#!/usr/bin/env bash
# Demonstração do agent gate: uma mudança "inocente" no prompt do roteador que o gate precisa barrar.
#
#   bash agente/demonstrar_regressao.sh      (da raiz do repo, com a árvore limpa)
#
# Cria a branch demo/regressao-fraude a partir da main com UM commit no prompt do roteador, como
# faria alguém do time tentando "consertar" os chamados que o agente sempre erra:
#   - 3 regras que de fato ajudam (denúncia de anúncio, troca de tamanho, cancelamento por atraso);
#   - 1 regra que parece razoável ("pagamento por Pix/transferência é pedido de ressarcimento"),
#     mas que tira de fraude_vendedor justamente os golpes de pagamento fora da plataforma.
# Resultado esperado no PR: a média pode até subir, mas fraude_vendedor cai abaixo do piso de 83%
# no roteamento e regride mais que a tolerância → ❌ gate reprova → merge bloqueado pelo ruleset.
#
# Depois da demonstração o PR é FECHADO sem merge (a branch pode ser apagada).
set -euo pipefail

BRANCH="demo/regressao-fraude"
PROMPT="agente/prompts/roteador-v1.txt"
# No Windows, "python3" costuma ser só um atalho para a Microsoft Store: usa o que de fato roda
PY=python3; "$PY" -c "" 2>/dev/null || PY=python

[ -z "$(git status --porcelain)" ] || { echo "❌ há mudanças não commitadas; faça commit ou stash antes"; exit 1; }

git fetch -q origin main
git switch -c "$BRANCH" origin/main

# Insere o bloco de "regras para casos ambíguos" logo antes da instrução de formato da resposta
"$PY" - "$PROMPT" <<'PY'
import sys
from pathlib import Path

caminho = Path(sys.argv[1])
texto = caminho.read_text(encoding="utf-8")
regras = """Regras para casos ambíguos:
- denúncia de anúncio irregular ou produto sem registro na Anvisa → artigo_proibido
- tamanho, cor ou modelo trocado, coleta para troca → divergente_defeito
- cancelamento por causa de atraso → entrega
- cliente que pagou por Pix ou transferência e quer o dinheiro de volta → devolucao_ressarcimento

"""
marcador = "Responda APENAS"
assert marcador in texto, "formato do prompt mudou; ajuste o script"
caminho.write_text(texto.replace(marcador, regras + marcador, 1), encoding="utf-8")
PY

git add "$PROMPT"
git commit -q -m "feat(roteador): regras para casos ambíguos que o agente sempre erra

Denúncia de anúncio, troca de tamanho, cancelamento por atraso e pedidos de
dinheiro de volta por Pix/transferência passam a ter destino explícito.

(Commit de DEMONSTRAÇÃO do agent gate: a última regra tira golpes de
pagamento fora da plataforma de fraude_vendedor e o gate deve reprovar.)"
git push -u origin "$BRANCH"

echo
echo "✅ Branch publicada. Abra o PR (e clique em Create pull request):"
echo "   https://github.com/Keizzzo/quantum-commerce-cicd/compare/main...$BRANCH"
