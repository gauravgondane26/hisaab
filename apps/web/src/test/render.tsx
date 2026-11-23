import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'
import { routes } from '../routes'

type Responses = Record<string, { status?: number; body: unknown; delay?: Promise<unknown> }>

/**
 * Stub fetch with canned JSON keyed by "METHOD /path", or a bare path for GET ("/documents").
 * A key with a query string ("/eval/dashboard?dataset=x") wins over the bare path.
 * Responses are read per call, so a test can change them between requests; `delay` holds a
 * response until it settles (to see optimistic UI). Unknown: 404.
 */
export function stubApi(responses: Responses) {
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url)
    const path = url.pathname.replace(/^\/api/, '')
    const get = request.method === 'GET'
    const match =
      responses[`${request.method} ${path}${url.search}`] ??
      (get ? responses[`${path}${url.search}`] : undefined) ??
      responses[`${request.method} ${path}`] ??
      (get ? responses[path] : undefined)
    await match?.delay
    return new Response(JSON.stringify(match?.body ?? { detail: 'Not Found' }), {
      status: match ? (match.status ?? 200) : 404,
      headers: { 'Content-Type': 'application/json' },
    })
  })
  vi.stubGlobal('fetch', fetch)
  return fetch
}

/** Render the real route tree at `path` with a fresh, non-retrying query client. */
export function renderRoute(path: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  return render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}
