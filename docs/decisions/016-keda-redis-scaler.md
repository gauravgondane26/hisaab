# 016: KEDA scales the worker on the RQ queue list

## Context

PLAN.md section 2 assumes RQ queues are Redis lists that KEDA's Redis scaler can read, to be
verified in W5. W5D32 adds the `ScaledObject` (min 1, max 5).

## Verified

On the kind cluster (RQ 3.0.0), with the worker scaled to 0 and one document uploaded:
`TYPE rq:queue:documents` was `list`, `LLEN` 1, holding `<document_id>_cheap`. RQ pushes job
ids with `rpush`/`lpush` onto `rq:queue:<name>` and pops them when a worker takes a job, so
the list holds waiting jobs only; a running job sits in RQ's started registry instead.

## Choice

- KEDA v2.21.0 (v2.21.1 was under two weeks old), installed by `make kind-up` from the
  release manifest with server-side apply.
- Redis trigger on `rq:queue:documents`, `listLength: 5` (target waiting jobs per worker),
  `pollingInterval: 5`, `cooldownPeriod: 60`, min 1, max 5. The worker Deployment has no
  `replicas` field, so re-applying never fights the HPA.
- The trigger's `address` must be Redis's full Service name: the KEDA operator resolves it
  from namespace `keda`. The base says `redis:6379`; overlays patch it.

## Why and limits

Waiting jobs are exactly the backlog a new worker could take, so list length is the right
signal. Max 5 caps parallel model calls. Because running jobs are not in the list, a burst
that is fully picked up reads as zero backlog and the HPA may scale down while workers are
mid-job; W5D33 makes that safe (graceful shutdown, abandoned-job requeue).

Measured: 20 uploads scaled the worker 1 → 4 (ceil(19 / 5)) about 14 s after upload; the
queue drained in under 2 minutes and all 20 documents finished.
