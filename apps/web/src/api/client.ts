import createClient from 'openapi-fetch'
import type { paths } from './schema'

// Same-origin: Vite's dev server (and nginx later) proxies /api to the FastAPI app.
export const API_BASE = `${window.location.origin}/api`

export const api = createClient<paths>({
  baseUrl: API_BASE,
  // Look fetch up per call so tests can stub it after import.
  fetch: (request) => globalThis.fetch(request),
})

export class ApiError extends Error {
  readonly status: number
  readonly detail: unknown

  constructor(status: number, detail: unknown) {
    super(`API request failed with status ${status}`)
    this.status = status
    this.detail = detail
  }
}

/** FastAPI's `detail` string when there is one, else a generic message. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = (error.detail as { detail?: unknown } | null)?.detail
    return typeof detail === 'string' ? detail : `request failed (HTTP ${error.status})`
  }
  return 'network error'
}

/** Return the response body, or throw ApiError so TanStack Query sees a failure. */
export async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request
  if (error !== undefined || data === undefined) {
    throw new ApiError(response.status, error)
  }
  return data
}
