# 015: Kubernetes base manifests

## Context

W5D30 needs Deployments for `web`, `api` and `worker` with probes and limits, in-cluster
Postgres and Redis, config, secrets and a migration Job (PLAN.md section 11). Three choices
weren't settled by the plan.

## Choices

1. **Worker probe through Redis.** The RQ worker has no HTTP port. `python -m
   hisaab_worker.probe` passes while a worker registered from this pod's hostname has a
   heartbeat within the worker TTL + 60 s. RQ refreshes the heartbeat once per dequeue
   timeout (TTL - 15 s) while idle, so the liveness probe judges over minutes (every 60 s, 3
   failures), not seconds. (Written with RQ's default 420 s TTL; decision 017 lowers it to
   60 s, `hisaab_worker.probe.WORKER_TTL_S`.)
2. **Redis is persisted** (StatefulSet, append-only file on a volume), not a throwaway
   Deployment. The daily LLM spend cap lives in Redis; losing it on restart would let a day's
   spend exceed `MAX_DAILY_SPEND_USD`.
3. **Config files from `config/`, not copies.** The worker mounts `prices.yaml` and
   `confidence.yaml` from a generated ConfigMap built from the repo's `config/` folder, so the
   base renders with `kubectl kustomize --load-restrictor LoadRestrictionsNone`. Copies under
   `deploy/` would drift from the files the eval and compose use.

Secrets: the base holds a template Secret with placeholder values; overlays replace it from a
gitignored env file. `DATABASE_URL` is built in each pod from `POSTGRES_PASSWORD`, so the
password lives in one key.

## Why

Each choice keeps an existing invariant (spend cap, prices are config) or uses what RQ
already records instead of adding an HTTP server or sidecar to the worker.
