import { describe, expect, test } from 'vitest'
import { stubApi } from '../test/render'
import { api, ApiError, unwrap } from './client'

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
})
