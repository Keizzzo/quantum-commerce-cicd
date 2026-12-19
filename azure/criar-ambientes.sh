#!/usr/bin/env bash
# Cria os DOIS ambientes do agente no Azure Web Apps — staging e produção — no mesmo plano B1.
# Rode no Azure Cloud Shell (Bash), que já vem com o `az` logado:
#
#   git clone -b feat/deploy https://github.com/Keizzzo/quantum-commerce-cicd && cd quantum-commerce-cicd
#   bash azure/criar-ambientes.sh
#
# Pode rodar de novo sem medo: os nomes são fixos (derivados da sua assinatura) e o `az` só atualiza o que existe.
#
# Por que dois apps num plano só? O PLANO é a máquina (é o que custa); os apps dividem a mesma máquina.
# Staging sai praticamente de graça. Deployment slots (o jeito "clássico" do Azure) exigem o plano S1, mais caro.
#
# Para apagar tudo no fim do curso:  az group delete -n rg-quantum-cicd --yes
set -euo pipefail

REGIAO="${REGIAO:-brazilsouth}"   # regiões permitidas na sua assinatura: brazilsouth, eastus2, southafricanorth,
                                  # mexicocentral, canadacentral (se faltar capacidade: REGIAO=eastus2 bash ...)
GRUPO="${GRUPO:-rg-quantum-cicd}"
PLANO="${PLANO:-plano-quantum-b1}"
# B1 (Basic) consome o crédito do Azure for Students — a Microsoft pediu para NÃO usar as ofertas "Free" (F1)
SKU="${SKU:-B1}"
# Nome do Web App vira <nome>.azurewebsites.net e precisa ser único no mundo: sufixo fixo tirado da assinatura
SUFIXO="$(az account show --query id -o tsv | tr -d '\r' | cut -c1-6)"
STAGING="quantum-agente-staging-${SUFIXO}"
PRODUCAO="quantum-agente-prod-${SUFIXO}"
INICIO="gunicorn app:app -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000 --timeout 120"

echo "→ Grupo de recursos $GRUPO em $REGIAO"
az group create -n "$GRUPO" -l "$REGIAO" -o none

echo "→ Plano $PLANO ($SKU, Linux)"
az appservice plan create -g "$GRUPO" -n "$PLANO" -l "$REGIAO" --is-linux --sku "$SKU" -o none

criar_app() {
  local app="$1" ambiente="$2"
  echo "→ Web App $app ($ambiente)"
  az webapp show -g "$GRUPO" -n "$app" -o none 2>/dev/null \
    || az webapp create -g "$GRUPO" -p "$PLANO" -n "$app" --runtime "PYTHON:3.12" -o none
  # Como iniciar a API (o mesmo comando do Dockerfile), sempre ligado e só HTTPS
  az webapp config set -g "$GRUPO" -n "$app" --startup-file "$INICIO" --always-on true -o none
  az webapp update -g "$GRUPO" -n "$app" --https-only true -o none
  # Variáveis de ambiente do app. SCM_DO_BUILD_DURING_DEPLOYMENT=true: o Azure roda o pip install no deploy.
  # LLM_PROVEDOR=simulado é só o valor de reserva: quem manda é gitops/<ambiente>/agents.yaml (o Git vence o portal).
  az webapp config appsettings set -g "$GRUPO" -n "$app" -o none --settings \
    SCM_DO_BUILD_DURING_DEPLOYMENT=true WEBSITES_PORT=8000 LLM_PROVEDOR=simulado AMBIENTE="$ambiente"
  # Apps novos vêm com a autenticação básica de deploy DESLIGADA; sem ela o publish profile dá 401
  az resource update -g "$GRUPO" --namespace Microsoft.Web --resource-type basicPublishingCredentialsPolicies \
    --parent "sites/$app" -n scm --set properties.allow=true -o none
  # Publish profile = a "senha de deploy" deste app. Vai para um secret do GitHub, NUNCA para o código.
  az webapp deployment list-publishing-profiles -g "$GRUPO" -n "$app" --xml > "perfil-${ambiente}.xml"
}

criar_app "$STAGING" staging
criar_app "$PRODUCAO" producao

cat <<FIM

✅ Ambientes criados em $REGIAO (plano $SKU compartilhado)

   AMBIENTE   NOME DO WEB APP                       URL
   staging    $STAGING   https://$STAGING.azurewebsites.net/
   producao   $PRODUCAO      https://$PRODUCAO.azurewebsites.net/

   Publish profiles (secrets do GitHub) salvos em:
     $(pwd)/perfil-staging.xml
     $(pwd)/perfil-producao.xml
   Para ver e copiar:  cat perfil-staging.xml

   ⚠️  Esses arquivos são SENHAS. Depois de colar no GitHub, apague:  rm perfil-*.xml
FIM
