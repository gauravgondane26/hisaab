# Decision records

One short record per decision that PLAN.md left open or that the build forced: context, choice, why. Records are not rewritten when a later decision changes them; the later record says what it replaces, and the earlier one carries a status line.

| # | Decision | Week | Status |
| --- | --- | --- | --- |
| [001](001-local-object-storage.md) | Local object storage is RustFS, not MinIO | W1 | Holds |
| [002](002-pdf-rendering-in-docker.md) | Synthetic invoice PDFs render in a Docker image | W1 | Holds |
| [003](003-ocr-storage-and-page-rendering.md) | OCR output in object storage; pages render with pypdfium2 | W1 | Holds |
| [004](004-llm-provider-and-models.md) | OpenAI; gpt-6-luna (cheap) and gpt-6.1-sol (strong) | W1 | Holds |
| [005](005-ocr-line-removal-and-gstin-repair.md) | Remove table lines before OCR; repair GSTIN look-alikes | W2 | Holds |
| [006](006-confidence-signals.md) | Confidence signals; model signal from two cheap samples | W2 | Partly replaced by 012 |
| [007](007-cascade-routing.md) | Cascade routing: what escalates, what the strong tier is told | W2 | Holds; threshold notes updated by 012 |
| [008](008-cost-accounting.md) | Cost accounting and the check against the provider's bill | W2 | Holds; bill comparison still open (W2D12) |
| [009](009-noisy-datasets.md) | Noisy synthetic datasets in place of public samples | W2 | Holds; MIDD dataset left to the owner |
| [010](010-gate1-middle-path.md) | Gate 1: keep the build order, calibrate in Week 3 | W2 | Done; outcome in 013 |
| [011](011-eval-on-demand-and-corrections-dataset.md) | Eval on demand; corrections as their own dataset | W3 | Holds; block `POST /eval/runs` in the cloud (W8D51) |
| [012](012-calibration-fixes.md) | Calibration fixes: missing values fail, OCR confidence, one sample | W3 | Holds |
| [013](013-gate1-rerun-headline.md) | Gate 1 re-run: the review-gated cheap model is the headline | W3 | Holds |
| [014](014-design-system.md) | Design system: the Vercel DESIGN.md plus status colours | W4 | Holds |
| [015](015-kubernetes-base.md) | Kubernetes base manifests | W5 | Holds |
| [016](016-keda-redis-scaler.md) | KEDA scales the worker on the RQ queue list | W5 | Holds |
| [017](017-worker-kill-safety.md) | Worker kill safety | W5 | Holds; retries narrowed by 018 |
| [018](018-failure-states-and-transient-retries.md) | Failure states and transient retries | W7 | Holds |
| [019](019-spend-cap-fails-documents.md) | The spend cap fails documents; `GET /spend` shows it | W7 | Holds |
| [020](020-input-limits.md) | Input limits and edge cases | W7 | Holds |
| [021](021-structured-logs.md) | Structured logs and request ids | W7 | Holds |
| [022](022-frontend-state.md) | Frontend state: TanStack Query, plain React state otherwise | W4 | Holds (recorded at W8D54) |
| [023](023-repo-data-and-secrets.md) | What data may live in the repo, and the W8D54 scan | W8 | Holds |

PLAN.md section 2 decisions are locked and have no records here, except where the build had to depart from one (001) or verify one (016).
