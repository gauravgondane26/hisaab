#!/usr/bin/env bash
# make kind-up: create the kind cluster (once), build and load the app images, create the
# Secret, apply the local overlay and wait until everything is up. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")/../.."
CLUSTER=hisaab
NS=hisaab
K="kubectl --context kind-$CLUSTER"

if ! kind get clusters | grep -qx "$CLUSTER"; then
  kind create cluster --config deploy/kind/cluster.yaml
fi

docker compose build api worker web
for app in api worker web; do docker tag "hisaab-$app:latest" "hisaab-$app:local"; done
kind load docker-image --name "$CLUSTER" hisaab-api:local hisaab-worker:local hisaab-web:local

# KEDA scales the worker (deploy/k8s/base/worker-scaledobject.yaml). Server-side apply: its
# CRDs are too large for the client-side last-applied annotation. Its admission webhook must
# be up before the ScaledObject is applied.
KEDA_VERSION=2.21.0
$K apply --server-side --force-conflicts \
  -f "https://github.com/kedacore/keda/releases/download/v$KEDA_VERSION/keda-$KEDA_VERSION.yaml" >/dev/null
$K -n keda wait --for=condition=Available deployment --all --timeout=300s

$K apply -f deploy/k8s/overlays/local/namespace.yaml

# Local-only credentials, plus LLM_API_KEY from .env (never printed, never written under deploy/).
key=$(grep -E '^LLM_API_KEY=' .env 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\r"' || true)
envfile=$(mktemp)
trap 'rm -f "$envfile"' EXIT
{
  echo "POSTGRES_PASSWORD=hisaab"
  echo "S3_ACCESS_KEY=hisaab"
  echo "S3_SECRET_KEY=hisaab-secret"
  echo "LLM_API_KEY=$key"
} > "$envfile"
$K -n "$NS" create secret generic hisaab-secrets --from-env-file="$envfile" \
  --dry-run=client -o yaml | $K apply -f -

existing=$($K -n "$NS" get deployment api -o name 2>/dev/null || true)
# A Job's pod template is immutable, so the migration Job is recreated on every run.
$K -n "$NS" delete job migrate --ignore-not-found
kubectl kustomize --load-restrictor LoadRestrictionsNone deploy/k8s/overlays/local | $K apply -f -
# Same :local tag, new image: restart existing pods so they pick up what was just loaded.
# (On first start the worker may restart a few times until Redis answers; that's expected.)
if [ -n "$existing" ]; then $K -n "$NS" rollout restart deployment api worker web; fi

$K -n "$NS" wait --for=condition=complete job/bucket-init job/migrate --timeout=300s
$K -n "$NS" rollout status deployment/api deployment/worker deployment/web --timeout=300s
echo "Up: http://localhost:8090 (kubectl context kind-$CLUSTER, namespace $NS)"
