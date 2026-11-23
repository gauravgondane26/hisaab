# 017: Worker kill safety

## Context

KEDA scales workers down while they may be mid-job (decision 016), and Gate 2 kills a worker
pod mid-job on purpose. `process()` already commits each step and resumes after the last one,
and `(document_id, tier)` is unique, so a rerun can't duplicate an attempt. What was missing
was getting the job rerun at all: RQ 3 moves a job whose worker died ("abandoned") to the
failed registry unless the job has retries left, so a killed worker left its document stuck.

## Choices

- **Graceful stop.** RQ already handles SIGTERM as a warm shutdown: no new jobs, finish the
  running one, exit. The worker pod's `terminationGracePeriodSeconds` is 120, well over a job
  (OCR plus one or two model calls).
- **Requeue abandoned jobs.** `enqueue_document` passes `Retry(max=2)` (`JOB_RETRIES`). RQ's
  started-job registry cleanup, run by any live worker, requeues an expired started job while
  it has retries left. This also retries ordinary exceptions twice; that is safe because steps
  resume, and the daily spend cap bounds the cost. W7D43 narrows retries to transient errors.
- **Recover in minutes, not ten.** Workers run registry cleanup every 60 s
  (`MAINTENANCE_INTERVAL_S`, RQ default 600 s) with a 60 s worker TTL (`WORKER_TTL_S`, RQ default
  420 s), because an idle worker only checks between blocking waits of TTL - 15 s. With the
  defaults, the first kill test took 481 s to recover; with these, 173 s. A started job's
  registry entry expires 90 s after its last heartbeat (RQ's 30 s monitoring interval + 60 s).

## Verified on kind (`make kind-kill-test`, 6 noisy synthetic invoices each)

- `KILL=force` (SIGKILL, grace 0) during OCR: the job was requeued (1 retry left) and finished;
  all 6 documents settled 173 s after the kill.
- `KILL=graceful` (SIGTERM): the pod finished its job before exiting (2 retries left, no
  requeue); all settled 104 s after the delete.
- Both: one cheap attempt per document, no `(document, tier)` with two attempts, one final
  value per field.

## Limits

A kill after a model call is billed but before its transaction commits pays for that call
twice; the attempt row is still written once.
