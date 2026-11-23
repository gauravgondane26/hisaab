#!/usr/bin/env bash
# make demo-k8s (Gate 2): upload 50 synthetic invoices, watch KEDA scale the workers up, SIGKILL
# one worker pod mid-job, wait for every document, then assert each finished exactly once.
# Spends real model money (every document's cheap tier, plus escalations); checks the worst case
# against what's left of the cluster's daily cap before uploading anything.
set -euo pipefail
cd "$(dirname "$0")/../.."
source deploy/kind/lib.sh
COUNT=${COUNT:-50}

# 50 from three synthetic sets: clean, scan-noised, and the held-out bordered layout.
files=($(ls eval/datasets/synthetic-v1/*.pdf eval/datasets/synthetic-scan/*.pdf \
  eval/datasets/synthetic-heldout/*.pdf | head -n "$COUNT"))
[ "${#files[@]}" = "$COUNT" ] || { echo "only ${#files[@]} PDFs found" >&2; exit 1; }

# Budget: the dearest document so far (+25%) times COUNT must fit in today's remaining cap.
# The cluster has its own Redis, so its ledger and cap are separate from docker-compose's.
spent_micro=$(redis GET "llm:spend:$(date -u +%F)"); spent_micro=${spent_micro:-0}
cap=$($K get configmap hisaab-config -o jsonpath='{.data.MAX_DAILY_SPEND_USD}')
worst_doc=$(sql "select coalesce(max(c), 0.01) from (select sum(cost_usd) c from extraction_attempts group by document_id) d")
python - "$spent_micro" "$cap" "$worst_doc" "$COUNT" <<'EOF' || exit 1
import sys
from decimal import Decimal
spent, cap, worst, n = Decimal(sys.argv[1]) / 10**6, Decimal(sys.argv[2]), Decimal(sys.argv[3]), int(sys.argv[4])
need = worst * Decimal("1.25") * n
print(f"budget: spent today ${spent:.4f} of ${cap}; worst case for {n} documents ${need:.4f}")
if spent + need > cap:
    sys.exit(f"refusing: worst case exceeds what's left of today's cap (${cap - spent:.4f})")
EOF

start=$(date +%s)
ids=()
for f in "${files[@]}"; do ids+=("$(upload "$f")"); done
in_list=$(sql_list "${ids[@]}")
echo "uploaded $COUNT documents in $(( $(date +%s) - start ))s"

max_ready=0
status_line() {
  local q r ready settled
  q=$(redis LLEN rq:queue:documents)
  r=$($K get deployment worker -o jsonpath='{.status.replicas}')
  ready=$($K get deployment worker -o jsonpath='{.status.readyReplicas}'); ready=${ready:-0}
  settled=$(( COUNT - $(pending "$in_list") ))
  [ "$ready" -gt "$max_ready" ] && max_ready=$ready
  echo "t+$(( $(date +%s) - start ))s  queue=$q  workers=$ready ready/$r  finished=$settled/$COUNT"
}

# Let KEDA scale up before the kill, so the kill lands on a busy, scaled-out deployment.
for _ in $(seq 1 30); do
  status_line
  [ "$max_ready" -ge 3 ] && break
  sleep 3
done

read -r victim job < <(running_job "${ids[@]}") || { echo "no job was seen running" >&2; exit 1; }
doc_status=$(sql "select status from documents where id = '${job%_cheap}'")
$K delete pod "$victim" --grace-period=0 --force 2>/dev/null
kill_at=$(( $(date +%s) - start ))
echo ">>> t+${kill_at}s  SIGKILLed $victim mid-job ($job, document status $doc_status)"

for _ in $(seq 1 300); do
  status_line
  [ "$(pending "$in_list")" = 0 ] && break
  sleep 5
done
total=$(( $(date +%s) - start ))

echo
echo "finished in ${total}s; peak $max_ready ready workers"
echo "killed job: status $(redis HGET "rq:job:$job" status), retries left $(redis HGET "rq:job:$job" retries_left)"
echo "documents by status:"
sql "select status, count(*) from documents where id in ($in_list) group by status"
echo "model cost of this run: \$$(sql "select coalesce(sum(cost_usd), 0) from extraction_attempts where document_id in ($in_list)")"
echo "attempts by tier: $(sql "select string_agg(tier || ' ' || n, ', ') from (select tier, count(*) n from extraction_attempts where document_id in ($in_list) group by tier) t")"
echo

if [ "$max_ready" -gt 1 ]; then echo "ok: KEDA scaled the workers out (peak $max_ready)"; else echo "FAIL: workers never scaled past 1" >&2; fail=1; fi
exactly_once_checks "$in_list" "$COUNT"
[ "$fail" = 0 ] && echo "PASS: Gate 2 demo" || echo "FAIL: Gate 2 demo" >&2
exit $fail
