#!/usr/bin/env bash
# make kind-kill-test [KILL=force|graceful]: upload a few synthetic invoices, delete the worker
# pod that is running one of them mid-job, then check that every document finishes with exactly
# one attempt per (document_id, tier) and one final value per field. Costs a few cheap-tier
# calls (plus any escalations).
#   force:    SIGKILL (grace 0), like a lost node: the job is abandoned and must be requeued.
#   graceful: SIGTERM, like a KEDA scale-down: the worker should finish the job, then exit.
set -euo pipefail
cd "$(dirname "$0")/../.."
source deploy/kind/lib.sh
KILL=${KILL:-force}
COUNT=${COUNT:-6}
DATASET=${DATASET:-eval/datasets/synthetic-scan}

ids=()
for f in $(ls "$DATASET"/*.pdf | head -n "$COUNT"); do ids+=("$(upload "$f")"); done
echo "uploaded ${#ids[@]} documents from $DATASET"
in_list=$(sql_list "${ids[@]}")

read -r victim job < <(running_job "${ids[@]}") || { echo "no job was seen running" >&2; exit 1; }
echo "job $job is running on pod $victim; status $(sql "select status from documents where id = '${job%_cheap}'")"

start=$(date +%s)
if [ "$KILL" = force ]; then
  $K delete pod "$victim" --grace-period=0 --force 2>/dev/null
else
  $K delete pod "$victim" --wait=false
fi
echo "deleted $victim ($KILL)"

for _ in $(seq 1 120); do
  [ "$(pending "$in_list")" = 0 ] && break
  sleep 5
done
echo "all settled $(( $(date +%s) - start ))s after the kill"

echo "killed job: status $(redis HGET "rq:job:$job" status), retries left $(redis HGET "rq:job:$job" retries_left)"
echo "documents by status:"
sql "select status, count(*) from documents where id in ($in_list) group by status"

exactly_once_checks "$in_list" "$COUNT"
exit $fail
