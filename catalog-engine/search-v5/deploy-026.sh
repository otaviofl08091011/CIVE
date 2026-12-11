#!/usr/bin/env bash
# Scoped staging deployment. Never changes main, V4, Supabase, or application.
set -Eeuo pipefail
PROJECT=project-583de53b-c8c1-479f-8ac
REGION=us-central1
REGISTRY="$REGION-docker.pkg.dev/$PROJECT/cive-runtime"
JOB=cive-catalog-v5
SERVICE=cive-search
WORKER_SA="cive-catalog-agent@$PROJECT.iam.gserviceaccount.com"
SEARCH_SA="cive-search-agent@$PROJECT.iam.gserviceaccount.com"
SECRET=cive-search-instance-secret
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
[[ "$(git rev-parse --show-toplevel)" == "$ROOT" ]]
REV="$(git rev-parse HEAD)"
[[ -z "$(git status --porcelain)" ]] || { echo "Use um clone limpo."; exit 1; }
gcloud run jobs describe "$JOB" --project="$PROJECT" --region="$REGION" --format='value(metadata.name)'
gcloud artifacts repositories describe cive-runtime --project="$PROJECT" --location="$REGION" --format='value(name)'
if [[ "${1:-}" != --apply ]]; then
  echo "Plano somente leitura: construir duas imagens, provisionar serviço IAM privado e atualizar exclusivamente $JOB."
  echo "Verifique Billing e AI Studio. Depois execute CIVE_COST_REVIEWED=1 bash catalog-engine/search-v5/deploy-026.sh --apply"
  exit 0
fi
[[ "${CIVE_COST_REVIEWED:-0}" == 1 ]] || { echo "Verifique cotas e custos antes de aplicar."; exit 1; }
FLASH="${CIVE_ENABLE_FLASH:-0}"
[[ "$FLASH" == 0 || "$FLASH" == 1 ]]
# Do not deploy while a previous execution is in flight.
gcloud run jobs executions list --job="$JOB" --project="$PROJECT" --region="$REGION" --format=json | python3 -c 'import json,sys; xs=json.load(sys.stdin); sys.exit(1) if any(not x.get("status",{}).get("completionTime") for x in xs) else None'
# Resolve and pin an official upstream digest. Never send GitHub or Gemini secrets to search.
BASE="${CIVE_SEARX_BASE:-}"
if [[ -z "$BASE" ]]; then
  DIGEST="$(docker buildx imagetools inspect docker.io/searxng/searxng:latest | awk '/^Digest:/ {print $2; exit}')"
  BASE="docker.io/searxng/searxng@$DIGEST"
fi
[[ "$BASE" =~ ^docker\.io/searxng/searxng@sha256:[a-f0-9]{64}$ ]] || { echo "Digest oficial inválido."; exit 1; }
echo "Base SearXNG: $BASE"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cp catalog-engine/search-v5/settings.yml "$TMP/"
printf 'FROM %s\nCOPY settings.yml /etc/searxng/settings.yml\nENV SEARXNG_SETTINGS_PATH=/etc/searxng/settings.yml\nEXPOSE 8080\n' "$BASE" > "$TMP/Dockerfile"
BUILD_TAG="p026-${REV:0:12}-$(date -u +%Y%m%d%H%M%S)"
SEARCH_IMAGE="$REGISTRY/cive-search:$BUILD_TAG"
JOB_IMAGE="$REGISTRY/cive-catalog-v5:$BUILD_TAG"
gcloud builds submit "$TMP" --project="$PROJECT" --region="$REGION" --machine-type=e2-standard-2 --timeout=600s --tag="$SEARCH_IMAGE"
gcloud builds submit catalog-engine/executores --project="$PROJECT" --region="$REGION" --machine-type=e2-standard-2 --timeout=600s --tag="$JOB_IMAGE"
SEARCH_DIGEST="$(gcloud artifacts docker images describe "$SEARCH_IMAGE" --project="$PROJECT" --format='value(image_summary.digest)')"
JOB_DIGEST="$(gcloud artifacts docker images describe "$JOB_IMAGE" --project="$PROJECT" --format='value(image_summary.digest)')"
[[ "$SEARCH_DIGEST" =~ ^sha256:[a-f0-9]{64}$ && "$JOB_DIGEST" =~ ^sha256:[a-f0-9]{64}$ ]]
# Existing unknown service is never overwritten.
if gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format=json > "$TMP/service.json" 2>/dev/null; then
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["metadata"]["labels"].get("cive-provao")=="026", "Existing service is not managed by this script"' "$TMP/service.json"
fi
# Dedicated search service identity; no project-wide IAM grants.
if ! gcloud iam service-accounts describe "$SEARCH_SA" --project="$PROJECT" >/dev/null 2>&1; then
  gcloud iam service-accounts create cive-search-agent --project="$PROJECT" --display-name="CIVE search isolated runtime"
fi
if ! gcloud secrets describe "$SECRET" --project="$PROJECT" >/dev/null 2>&1; then
  openssl rand -hex 32 | gcloud secrets create "$SECRET" --project="$PROJECT" --replication-policy=automatic --data-file=-
fi
gcloud secrets add-iam-policy-binding "$SECRET" --project="$PROJECT" --member="serviceAccount:$SEARCH_SA" --role=roles/secretmanager.secretAccessor --quiet >/dev/null
gcloud run deploy "$SERVICE" --project="$PROJECT" --region="$REGION" --image="$REGISTRY/cive-search@$SEARCH_DIGEST" --service-account="$SEARCH_SA" --port=8080 --no-allow-unauthenticated --invoker-iam-check --min-instances=0 --max-instances=1 --concurrency=1 --cpu=1 --memory=512Mi --timeout=35s --no-cpu-boost --labels=cive-provao=026 --set-env-vars=SEARXNG_PORT=8080,SEARXNG_BIND_ADDRESS=0.0.0.0,SEARXNG_LIMITER=false --set-secrets="SEARXNG_SECRET=$SECRET:latest" --quiet
gcloud run services add-iam-policy-binding "$SERVICE" --project="$PROJECT" --region="$REGION" --member="serviceAccount:$WORKER_SA" --role=roles/run.invoker --quiet >/dev/null
gcloud run services get-iam-policy "$SERVICE" --project="$PROJECT" --region="$REGION" --format=json | python3 -c 'import json,sys; d=json.load(sys.stdin); assert not any(m in ("allUsers","allAuthenticatedUsers") for b in d.get("bindings",[]) for m in b.get("members",[])), "public IAM binding"'
URL="$(gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format='value(status.url)')"
[[ "$URL" =~ ^https://[a-z0-9.-]+\.run\.app$ ]]
HTTP="$(curl -sS --connect-timeout 8 --max-time 15 -o /dev/null -w '%{http_code}' "$URL/search?q=teste&format=json")"
[[ "$HTTP" == 401 || "$HTTP" == 403 ]] || { echo "Acesso sem token não foi negado como esperado ($HTTP). Pare."; exit 1; }
# Keep previous image digest in terminal for rollback. Preserve existing secret bindings.
OLD="$(gcloud run jobs describe "$JOB" --project="$PROJECT" --region="$REGION" --format=json | python3 -c 'import json,sys; print(json.load(sys.stdin)["spec"]["template"]["spec"]["template"]["spec"]["containers"][0]["image"])')"
echo "Imagem anterior: $OLD"
echo "Imagem nova: $REGISTRY/cive-catalog-v5@$JOB_DIGEST"
gcloud run jobs update "$JOB" --project="$PROJECT" --region="$REGION" --image="$REGISTRY/cive-catalog-v5@$JOB_DIGEST" --command=python --update-env-vars="CIVE_ALLOW_SEARCH=1,CIVE_SEARCH_AUTH=cloud_run,CIVE_SEARCH_URL=$URL,CIVE_MAX_MODEL_CALLS=12,CIVE_ALLOW_ESCALATION=0,CIVE_QUOTA_REVIEWED=0,CIVE_ALLOW_GROUNDING=0" --quiet
# Two bounded discovery queries only. No LLM calls or catalog writes.
if ! gcloud run jobs execute "$JOB" --project="$PROJECT" --region="$REGION" --args=cloud_v5.py,--search-smoke --wait; then
  gcloud run jobs update "$JOB" --project="$PROJECT" --region="$REGION" --update-env-vars=CIVE_ALLOW_SEARCH=0,CIVE_ALLOW_ESCALATION=0,CIVE_QUOTA_REVIEWED=0 --quiet
  echo "Smoke test falhou. Busca e escalada desativadas; serviço privado preservado para diagnóstico."
  exit 2
fi
if [[ "$FLASH" == 1 ]]; then
  gcloud run jobs update "$JOB" --project="$PROJECT" --region="$REGION" --update-env-vars=CIVE_ALLOW_ESCALATION=1,CIVE_QUOTA_REVIEWED=1,CIVE_ESCALATION_MODEL=gemini-3.8-flash --quiet
fi
echo "PROVAO-026_SEARCH_SMOKE_OK; nenhuma chamada Gemini ou escrita no catalogo pelo smoke."
echo "REV=$REV SEARCH=$URL SEARCH_DIGEST=$SEARCH_DIGEST JOB_DIGEST=$JOB_DIGEST"
echo "Execute um único GTIN somente após revisar cotas. Não há agendamento automático."
