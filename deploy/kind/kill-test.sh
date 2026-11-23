#!/usr/bin/env bash
# make kind-kill-test [KILL=force|graceful]: upload a few synthetic invoices, delete the worker
# pod that is running one of them mid-job, then check that every document finishes with exactly
# one attempt per (document_id, tier) and one final value per field. Costs a few cheap-tier
# calls (plus any escalations).
#   force:    SIGKILL (grace 0), like a lost node: the job is abandoned and must be requeued.
#   graceful: SIGTERM, like a KEDA scale-down: the worker should finish the job, then exit.
set -euo pipefail
cd "$(dirname "$0")/../.."
K="kubectl --context kind-hisaab -n hisaab"
BASE=${BASE:-http://localhost:8090/api}
KILL=${KILL:-force}
COUNT=${COUNT:-6}
DATASET=${DATASET:-eval/datasets/synthetic-scan}

redis() { $K exec redis-0 -- redis-cli "$@" | tr -d '\r'; }
sql() { $K exec postgres-0 -- psql -U hisaab -d hisaab -tAc "$1" | tr -d '\r'; }
json() { python -c "import sys, json; print(json.load(sys.stdin)$1)"; }

ids=()
for f in $(ls "$DATASET"/*.pdf | head -n "$COUNT"); do
  ids+=("$(curl -fsS -F "file=@$f;type=application/pdf" "$BASE/documents" | json "['id']")")
done
echo "uploaded ${#ids[@]} documents from $DATASET"
in_list=$(printf "'%s'," "${ids[@]}"); in_list=${in_list%,}

# A job that a worker has started: its hash names the worker, whose hash names the pod.
victim="" job=""
for _ in $(seq 1 200); do
  for id in "${ids[@]}"; do
    if [ "$(redis HGET "rq:job:${id}_cheap" status)" = started ]; then
      worker=$(redis HGET "rq:job:${id}_cheap" worker_name)
      victim=$(redis HGET "rq:worker:$worker" hostname)
      job="${id}_cheap"
      break 2
    fi
  done
  sleep 0.3
done
[ -n "$victim" ] || { echo "no job was seen running" >&2; exit 1; }
echo "job $job is running on pod $victim; status $(sql "select status from documents where id = '${job%_cheap}'")"

start=$(date +%s)
if [ "$KILL" = force ]; then
  $K delete pod "$victim" --grace-period=0 --force 2>/dev/null
else
  $K delete pod "$victim" --wait=false
fi
echo "deleted $victim ($KILL)"

for _ in $(seq 1 120); do
  pending=$(sql "select count(*) from documents where id in ($in_list) and status not in ('done', 'needs_review', 'failed')")
  [ "$pending" = 0 ] && break
  sleep 5
done
echo "all settled $(( $(date +%s) - start ))s after the kill"

echo "killed job: status $(redis HGET "rq:job:$job" status), retries left $(redis HGET "rq:job:$job" retries_left)"
echo "documents by status:"
sql "select status, count(*) from documents where id in ($in_list) group by status"

fail=0
check() {  # check <description> <query that must return 0>
  local n; n=$(sql "$2")
  if [ "$n" = 0 ]; then echo "ok: $1"; else echo "FAIL: $1 ($n)" >&2; fail=1; fi
}
check "every document finished" \
  "select count(*) from documents where id in ($in_list) and status not in ('done', 'needs_review')"
check "exactly one cheap attempt per document" \
  "select $COUNT - count(*) from extraction_attempts where tier = 'cheap' and document_id in ($in_list)"
check "no (document, tier) with more than one attempt" \
  "select count(*) from (select 1 from extraction_attempts where document_id in ($in_list) group by document_id, tier having count(*) > 1) d"
check "no field with more than one final value" \
  "select count(*) from (select 1 from final_fields where document_id in ($in_list) group by document_id, field_name having count(*) > 1) d"
check "every document has its final fields" \
  "select count(*) from documents d where id in ($in_list) and not exists (select 1 from final_fields f where f.document_id = d.id)"
exit $fail
