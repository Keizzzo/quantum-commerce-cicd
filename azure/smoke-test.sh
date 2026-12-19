#!/usr/bin/env bash
# Smoke test pós-deploy: "o agente que acabou de ir ao ar está de pé, é a versão certa e responde?"
#
#   bash azure/smoke-test.sh https://quantum-agente-staging-95ccca.azurewebsites.net <sha-do-commit>
#
# Não mede qualidade (isso é o eval/gate, antes do merge). Mede o que só dá para ver DEPOIS do deploy:
#   1. a versão no ar é o commit que a esteira testou (e não a anterior, ainda em cache/reiniciando);
#   2. o front abre;
#   3. um chamado de verdade volta com resposta e categoria válida;
#   4. quanto tempo levou (vai para o resumo da execução e para o book de métricas).
# Qualquer falha → exit 1 → o job fica vermelho e a promoção para produção NÃO acontece.
set -euo pipefail

URL="${1:?informe a URL do app}"
ESPERADO="${2:-}"
TENTATIVAS="${TENTATIVAS:-40}"   # 40 × 15 s = 10 min: o Azure roda o pip install no primeiro deploy
# No Windows, "python3" costuma ser só um atalho para a Microsoft Store: usa o que de fato roda
PY=python3; "$PY" -c "" 2>/dev/null || PY=python

echo "→ Esperando $URL/saude responder${ESPERADO:+ com o commit ${ESPERADO:0:7}}"
for i in $(seq 1 "$TENTATIVAS"); do
  saude=$(curl -s --max-time 30 "$URL/saude" || true)
  if echo "$saude" | grep -q '"status":"ok"'; then
    if [ -z "$ESPERADO" ] || echo "$saude" | grep -q "\"commit\":\"$ESPERADO\""; then
      echo "  ✓ no ar (tentativa $i): $saude"
      break
    fi
    echo "  … tentativa $i: no ar, mas ainda com a versão anterior"
  else
    echo "  … tentativa $i: ainda subindo"
  fi
  [ "$i" -eq "$TENTATIVAS" ] && { echo "❌ não ficou pronto com a versão esperada"; exit 1; }
  sleep 15
done

echo "→ Front"
curl -sf --max-time 30 "$URL/" | grep -q "Atendimento Quantum Commerce" && echo "  ✓ front abre"

echo "→ Chamado de teste"
# -w acrescenta, numa linha extra, o tempo total da requisição medido pelo próprio curl.
# O corpo vai pela entrada padrão (--data-binary @-), não como argumento: no Windows (Git Bash) os
# argumentos perdem os acentos na conversão de codificação e a API devolvia 400. Pelo stdin os bytes
# UTF-8 chegam intactos em qualquer sistema.
saida=$(curl -sf --max-time 60 -X POST "$URL/chamado" -H 'content-type: application/json' \
  --data-binary @- -w '\n%{time_total}' <<'JSON'
{"texto": "Meu pedido está atrasado há 6 dias úteis, o que eu faço?"}
JSON
)
resposta=$(echo "$saida" | head -n -1)
latencia=$(echo "$saida" | tail -n 1)
echo "  $resposta"
echo "$resposta" | "$PY" -c '
import json, sys
r = json.load(sys.stdin)
validas = {"entrega", "divergente_defeito", "fraude_vendedor", "falsificado", "artigo_proibido",
           "devolucao_ressarcimento"}
categoria = r["categoria"]
assert r["resposta"].strip(), "resposta vazia"
if r.get("modo") == "humano":  # kill switch ligado no gitops: resposta de atendimento humano é o esperado
    print("  ✓ kill switch ligado: chamado encaminhado para atendimento humano")
else:
    assert categoria in validas, "categoria inválida: " + categoria
print("  ✓ categoria=" + categoria + " ambiente=" + r["ambiente"] + " config=" + r["config_versao"]
      + " modelo=" + r["modelo"])
'
printf '  ✓ latência do chamado: %.2f s\n' "$latencia"

if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  printf '### ✅ Smoke test OK\n\n| | |\n|---|---|\n| URL | %s |\n| Commit | `%s` |\n| Latência do chamado | %.2f s |\n' \
    "$URL" "${ESPERADO:0:7}" "$latencia" >> "$GITHUB_STEP_SUMMARY"
fi
