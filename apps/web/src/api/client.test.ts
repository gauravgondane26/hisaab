import { describe, expect, test } from 'vitest'
import { stubApi } from '../test/render'
import { api, ApiError, retryQuery, unwrap } from './client'

describe('api client', () => {
  test('calls the API under /api on the same origin', async () => {
    const fetch = stubApi({ '/eval/runs': { body: [] } })
    await expect(unwrap(api.GET('/eval/runs'))).resolves.toEqual([])
    expect(new URL(fetch.mock.calls[0][0].url).pathname).toBe('/api/eval/runs')
  })

  test('unwrap throws ApiError with the status and body on failure', async () => {
    stubApi({ '/documents': { status: 422, body: { detail: 'bad' } } })
    const error = await unwrap(api.GET('/documents')).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 422, detail: { detail: 'bad' } })
  })

  test('retries once for network and server errors, never for 4xx', () => {
    expect(retryQuery(0, new TypeError('Failed to fetch'))).toBe(true)
    expect(retryQuery(0, new ApiError(503, null))).toBe(true)
    expect(retryQuery(1, new ApiError(503, null))).toBe(false)
    expect(retryQuery(0, new ApiError(404, null))).toBe(false)
    expect(retryQuery(0, new ApiError(422, null))).toBe(false)
  })
})
