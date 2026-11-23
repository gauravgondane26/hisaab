# Shared helpers for the kind scripts (sourced, not run). Expects to run from the repo root.
K="kubectl --context kind-hisaab -n hisaab"
BASE=${BASE:-http://localhost:8090/api}

redis() { $K exec redis-0 -- redis-cli "$@" | tr -d '\r'; }
sql() { $K exec postgres-0 -- psql -U hisaab -d hisaab -tAc "$1" | tr -d '\r'; }
json() { python -c "import sys, json; print(json.load(sys.stdin)$1)"; }

# upload <pdf>: prints the new document id. Retries transport errors: on this machine the host
# port into kind (Docker Desktop forwarding) has reset a connection mid-run before nginx saw it.
upload() { curl -fsS --retry 3 --retry-all-errors -F "file=@$1;type=application/pdf" "$BASE/documents" | json "['id']"; }

# sql_list <id>...: the ids as a SQL list for `in (...)`.
sql_list() { local s; s=$(printf "'%s'," "$@"); echo "${s%,}"; }

# running_job <id>...: waits until one of these documents' jobs is running and prints
# "<pod> <job id>". RQ's job hash names the worker; the worker's hash names its host (the pod).
running_job() {
  local id worker
  for _ in $(seq 1 400); do
    for id in "$@"; do
      if [ "$(redis HGET "rq:job:${id}_cheap" status)" = started ]; then
        worker=$(redis HGET "rq:job:${id}_cheap" worker_name)
        echo "$(redis HGET "rq:worker:$worker" hostname) ${id}_cheap"
        return 0
      fi
    done
    sleep 0.3
  done
  return 1
}

# pending <sql list>: documents not yet in a final state.
pending() {
  sql "select count(*) from documents where id in ($1) and status not in ('done', 'needs_review', 'failed')"
}

# exactly_once_checks <sql list> <count>: the Gate 2 assertions; sets fail=1 on any failure.
exactly_once_checks() {
  local in_list=$1 count=$2
  check "every document finished" \
    "select count(*) from documents where id in ($in_list) and status not in ('done', 'needs_review')"
  check "exactly one cheap attempt per document" \
    "select $count - count(*) from extraction_attempts where tier = 'cheap' and document_id in ($in_list)"
  check "no (document_id, tier) with more than one attempt (the job key)" \
    "select count(*) from (select 1 from extraction_attempts where document_id in ($in_list) group by document_id, tier having count(*) > 1) d"
  check "no field with more than one final value" \
    "select count(*) from (select 1 from final_fields where document_id in ($in_list) group by document_id, field_name having count(*) > 1) d"
  check "every document has its final fields" \
    "select count(*) from documents d where id in ($in_list) and not exists (select 1 from final_fields f where f.document_id = d.id)"
}

fail=0
check() {  # check <description> <query that must return 0>
  local n; n=$(sql "$2")
  if [ "$n" = 0 ]; then echo "ok: $1"; else echo "FAIL: $1 ($n)" >&2; fail=1; fi
}
