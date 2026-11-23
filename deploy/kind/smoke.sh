#!/usr/bin/env bash
# make kind-smoke: upload one synthetic invoice through the cluster's web/nginx entry point and
# wait until the worker has taken it through OCR and the cascade. One cheap-tier model call.
set -euo pipefail
cd "$(dirname "$0")/../.."
BASE=${BASE:-http://localhost:8090/api}
PDF=${PDF:-eval/datasets/synthetic-heldout/0005.pdf}

field() { python -c "import sys, json; print(json.load(sys.stdin)$1)"; }

id=$(curl -fsS -F "file=@$PDF;type=application/pdf" "$BASE/documents" | field "['id']")
echo "uploaded $PDF as $id"

for _ in $(seq 1 60); do
  status=$(curl -fsS "$BASE/documents/$id" | field "['status']")
  case "$status" in
    done|needs_review)
      fields=$(curl -fsS "$BASE/documents/$id" | field "['final_fields'].__len__()")
      curl -fsS -o /dev/null "$BASE/documents/$id/pages/1"
      echo "ok: $status, $fields final fields, page image served"
      exit 0 ;;
    failed)
      echo "failed: $(curl -fsS "$BASE/documents/$id")" >&2
      exit 1 ;;
  esac
  sleep 3
done
echo "timed out waiting for $id (last status: $status)" >&2
exit 1
