#!/usr/bin/env bash
set -Eeuo pipefail
PROJECT=project-583de53b-c8c1-479f-8ac
REGION=us-central1
JOB=cive-catalog-v5
SA="cive-catalog-agent@$PROJECT.iam.gserviceaccount.com"
SECRET=TAVILY_API_KEY
cd "$(dirname "$0")/../.."
[[ -z "$(git status --porcelain)" ]] || { echo "Use um clone limpo"; exit 1; }
[[ "${1:-}" == --apply && "${CIVE_COST_REVIEWED:-0}" == 1 ]] || { echo "Após verificar o plano gratuito e desativar pay-as-you-go: CIVE_COST_REVIEWED=1 bash catalog-engine/search-v5/deploy-tavily.sh --apply"; exit 0; }
gcloud run jobs describe "$JOB" --project="$PROJECT" --region="$REGION" --format='value(metadata.name)'
gcloud run jobs executions list --job="$JOB" --project="$PROJECT" --region="$REGION" --format=json | python3 -c 'import json,sys; sys.exit(1) if any(not x.get("status",{}).get("completionTime") for x in json.load(sys.stdin)) else None'
# No credentials enter git, build args, terminal history, or logs.
if [[ "${CIVE_USE_EXISTING_SECRET:-0}" == 1 ]]; then
  # Mobile-friendly: never read or display the secret payload.
  gcloud secrets describe "$SECRET" --project="$PROJECT" --format='value(name)' >/dev/null
  STATE="$(gcloud secrets versions describe latest --secret="$SECRET" --project="$PROJECT" --format='value(state)')"
  [[ "$STATE" == ENABLED ]] || { echo "Cadastre uma versão habilitada de TAVILY_API_KEY no Secret Manager."; exit 1; }
  echo "Secret existente confirmado; nenhum valor lido."
else
  read -rsp "Cole a NOVA chave Tavily (entrada oculta): " KEY </dev/tty
  echo
  [[ "$KEY" == tvly-* ]] || { unset KEY; echo "Chave inválida"; exit 1; }
  if gcloud secrets describe "$SECRET" --project="$PROJECT" >/dev/null 2>&1; then
    printf '%s' "$KEY" | gcloud secrets versions add "$SECRET" --project="$PROJECT" --data-file=-
  else
    printf '%s' "$KEY" | gcloud secrets create "$SECRET" --project="$PROJECT" --replication-policy=automatic --data-file=-
  fi
  unset KEY
fi
gcloud secrets add-iam-policy-binding "$SECRET" --project="$PROJECT" --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor --quiet >/dev/null
TAG="tavily-$(git rev-parse --short=12 HEAD)-$(date -u +%Y%m%d%H%M%S)"
REPO="$REGION-docker.pkg.dev/$PROJECT/cive-runtime/cive-catalog-v5"
gcloud builds submit catalog-engine/executores --project="$PROJECT" --region="$REGION" --machine-type=e2-standard-2 --timeout=600s --tag="$REPO:$TAG"
DIGEST="$(gcloud artifacts docker images describe "$REPO:$TAG" --project="$PROJECT" --format='value(image_summary.digest)')"
[[ "$DIGEST" =~ ^sha256:[a-f0-9]{64}$ ]]
gcloud run jobs update "$JOB" --project="$PROJECT" --region="$REGION" --image="$REPO@$DIGEST" --update-secrets="$SECRET=$SECRET:latest" --update-env-vars=CIVE_ALLOW_SEARCH=1,CIVE_SEARCH_PROVIDER=tavily,CIVE_SEARCH_URL=https://api.tavily.com,CIVE_TAVILY_QUOTA_REVIEWED=1,CIVE_TAVILY_MAX_REQUESTS=6,CIVE_ALLOW_ESCALATION=0,CIVE_QUOTA_REVIEWED=0 --quiet
if ! gcloud run jobs execute "$JOB" --project="$PROJECT" --region="$REGION" --args=cloud_v5.py,--search-smoke --wait; then
  gcloud run jobs update "$JOB" --project="$PROJECT" --region="$REGION" --update-env-vars=CIVE_ALLOW_SEARCH=0,CIVE_ALLOW_ESCALATION=0 --quiet
  echo "TAVILY_SMOKE_FAILED; pesquisa desativada, verificar logs."
  exit 2
fi
echo "TAVILY_SMOKE_OK; pesquisa externa conectada; sem chamada Gemini, sem escrita no catálogo."
echo "Imagem: $REPO@$DIGEST"
