# 022: Frontend state: TanStack Query for server state, plain React state otherwise

**Context.** PLAN.md section 15 leaves frontend state open, with a default: TanStack Query for server state, plain React state otherwise, "add nothing heavier". The default was taken in W4D22 but never written down; W8D54's review of the decision records found the gap.

**Choice.** The section 15 default, unchanged:
- **Server state** (documents, eval runs, the dashboard, `GET /spend`) goes through TanStack Query, with one `queryOptions` factory per endpoint in `apps/web/src/api/queries.ts` and typed calls through `openapi-fetch` (`src/api/client.ts`). Polling is a query option (`refetchInterval` while a document is processing, every minute for the spend banner).
- **Writes** are TanStack mutations. Corrections and accepts patch the cached document at once and roll back on error (`src/api/review.ts`); a retry stores the document the API returns (`src/api/retry.ts`).
- **UI state** that is shareable lives in the URL (the dashboard's `?dataset=` and `?hide=`); the rest is plain React state or a small hook (`useFieldFocus`).
- No global store (Redux, Zustand or similar).

**Why.** Nearly all state in the app is a copy of what the API returns, which is the problem TanStack Query solves: caching, polling, retries and optimistic updates in one place. What remains (the hovered field, the open editor) is local to one page. A global store would add a second copy of server data to keep in sync.
