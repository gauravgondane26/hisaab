# 023: What data may live in the repo, and the W8D54 scan

**Context.** PLAN.md rules 2 and 3 and the section 14 checklist: no real personal or financial data and no secrets anywhere in the repo, which goes public with the README in Week 8. W8D54 scanned the working tree and the whole git history before that.

**Choice: what is allowed.**
- **Synthetic invoices** from the seeded generator (`eval/datasets/synthetic-*`): Faker names and addresses, random GSTINs that pass the checksum. A random GSTIN could in principle match a real registration; with about 3 × 10¹² possible PAN-style cores, that is negligible, and no real business details accompany it.
- **Eight third-party sample images** (`eval/datasets/external/kaggle-invoices/`), redistributed unmodified under ODbL / DbCL with attribution in `SOURCE.md`. They are generated, not real: Faker addresses (military `PSC … APO` boxes), US tax ids in the 9xx range that real SSNs never use, IBANs with invented bank codes. Batches 2 and 3 of that dataset, which looked real, were left out when the samples were chosen (W2D0).
- **Real GSTINs of listed companies in validator tests** (`packages/validators/tests/test_gstin.py`, labelled there). The project's own rule needs at least three known-valid GSTINs, and a GSTIN is a public business identifier, printed on every invoice the company issues and searchable on the GST portal. It is not personal or financial data, so these stay.
- **Local development credentials** (`hisaab` / `hisaab-secret` in `docker-compose.yml`, `.env.example`, CI service containers, test fixtures) and the placeholder Kubernetes Secret (`change-me`). They only ever protect throwaway local or CI services.
- **Real invoices only in `eval/datasets/private/`**, which is gitignored and has never been committed.

**What the scan found (2026-11-26): nothing to remove.**

| Check | Result |
| --- | --- |
| `detect-secrets scan` over tracked files | Only lockfile integrity hashes, a fake git SHA in a test, the local credentials and placeholder above |
| Key formats over every commit's diff (OpenAI / Anthropic `sk-`, AWS `AKIA`, GitHub tokens, Slack tokens, Google API keys, private-key blocks, non-empty `*_API_KEY=` lines) | No match |
| File paths ever committed (`.env`, keys, dumps, databases, `private/`) | Only `.env.example`, the placeholder Secret and a CSS file named `tokens.css` |
| Email addresses in file contents, current and past | None; the owner's address appears only in commit author lines |
| Indian mobile-number patterns in tracked text | None |

gitleaks was the intended history scanner but needs Docker, which wasn't running; the pattern scan above covers the same key formats over `git log -p --all`.

**How to re-run.** `uvx detect-secrets scan` for the tree; for history, `git log --all -p` piped through a grep for the key formats listed above. Run it again before any new dataset, sample file or config is committed.

**Why.** The public repo is the portfolio, so its data has to be explainable line by line. Keeping public company GSTINs and generated samples, with their provenance written next to them, is honest and keeps the tests meaningful; anything that can't be explained that way doesn't get committed.
