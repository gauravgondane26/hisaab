import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { documentsQuery, PROCESSING_POLL_MS } from '../api/queries'
import type { DocumentListItem } from '../documents'
import { formatDateTime } from '../format'
import { renderRoute, stubApi } from '../test/render'

function doc(overrides: Partial<DocumentListItem>): DocumentListItem {
  return {
    id: crypto.randomUUID(),
    filename: 'invoice.pdf',
    content_type: 'application/pdf',
    doc_type: 'gst_invoice',
    status: 'done',
    created_at: '2026-11-20T09:00:00Z',
    field_count: 0,
    review_count: 0,
    min_confidence: null,
    ...overrides,
  }
}

const pdf = () => new File(['%PDF-1.7'], 'new.pdf', { type: 'application/pdf' })

describe('queue page', () => {
  test('shows counts per document and status totals in the order the API sends', async () => {
    stubApi({
      '/documents': {
        body: [
          doc({
            filename: 'a.pdf',
            status: 'needs_review',
            field_count: 18,
            review_count: 2,
            min_confidence: '0.4500',
          }),
          doc({ filename: 'b.pdf', status: 'ocr_done' }),
          doc({ filename: 'c.pdf', status: 'done', field_count: 18, min_confidence: '0.9100' }),
        ],
      },
    })
    renderRoute('/')

    const rows = await screen.findAllByRole('row')
    expect(rows.slice(1).map((r) => within(r).getAllByRole('cell')[0].textContent)).toEqual([
      'a.pdf',
      'b.pdf',
      'c.pdf',
    ])
    expect(within(rows[1]).getByText('2 of 18')).toBeInTheDocument()
    expect(within(rows[1]).getByText('0.45')).toBeInTheDocument()
    expect(within(rows[2]).getAllByText('—')).toHaveLength(2)
    expect(screen.getByText('1 need review · 1 processing · 1 done')).toBeInTheDocument()
  })

  test('picking a file uploads it and refreshes the list', async () => {
    const responses = {
      '/documents': { body: [] as DocumentListItem[] },
      'POST /documents': { status: 201, body: { id: 'x', status: 'uploaded' } },
    }
    const fetch = stubApi(responses)
    renderRoute('/')
    await screen.findByText('No documents yet. Upload an invoice to start.')

    responses['/documents'].body = [doc({ filename: 'new.pdf', status: 'uploaded' })]
    fireEvent.change(screen.getByLabelText('Invoice files'), { target: { files: [pdf()] } })

    expect(await screen.findByRole('link', { name: 'new.pdf' })).toBeInTheDocument()
    const post = fetch.mock.calls.map(([r]) => r).find((r) => r.method === 'POST')!
    expect(new URL(post.url).pathname).toBe('/api/documents')
  })

  test('dropping a file uploads it', async () => {
    const fetch = stubApi({
      '/documents': { body: [] },
      'POST /documents': { status: 201, body: { id: 'x', status: 'uploaded' } },
    })
    renderRoute('/')
    const zone = (await screen.findByText('Drop PDF, PNG or JPEG invoices here')).parentElement!

    fireEvent.drop(zone, { dataTransfer: { files: [pdf()] } })

    await waitFor(() => expect(fetch.mock.calls.some(([r]) => r.method === 'POST')).toBe(true))
  })

  test('a rejected upload shows the API reason and can be dismissed', async () => {
    stubApi({
      '/documents': { body: [] },
      'POST /documents': { status: 415, body: { detail: 'only PDF, PNG or JPEG' } },
    })
    renderRoute('/')
    await screen.findByText('No documents yet. Upload an invoice to start.')

    fireEvent.change(screen.getByLabelText('Invoice files'), {
      target: { files: [new File(['hi'], 'notes.txt', { type: 'text/plain' })] },
    })

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('notes.txt: only PDF, PNG or JPEG')
    fireEvent.click(within(alert).getByRole('button', { name: 'Dismiss' }))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  test('a failed row says which step failed and retries from there', async () => {
    const failed = doc({
      filename: 'broken.pdf',
      status: 'failed',
      failed_step: 'ocr',
      failure_reason: 'PdfiumError: Failed to load document (PDFium: Data format error).',
    })
    const fetch = stubApi({
      '/documents': { body: [failed] },
      [`POST /documents/${failed.id}/retry`]: { status: 202, body: { ...failed, status: 'uploaded' } },
    })
    renderRoute('/')

    const note = await screen.findByText('OCR failed')
    expect(note).toHaveAttribute('title', failed.failure_reason)
    fireEvent.click(screen.getByRole('button', { name: 'Retry broken.pdf' }))
    await waitFor(() => expect(fetch.mock.calls.some(([r]) => r.method === 'POST')).toBe(true))
    const post = fetch.mock.calls.map(([r]) => r).find((r) => r.method === 'POST')!
    expect(new URL(post.url).pathname).toBe(`/api/documents/${failed.id}/retry`)
  })

  test('the spend-cap banner shows only while the cap is reached', async () => {
    const spend = (capped: boolean) => ({
      day: '2026-11-24',
      spent_usd: capped ? '1.004500' : '0.250000',
      cap_usd: '1.00',
      capped,
      resets_at: '2026-11-25T00:00:00Z',
    })
    const responses: Parameters<typeof stubApi>[0] = {
      '/documents': { body: [doc({})] },
      '/spend': { body: spend(true) },
    }
    stubApi(responses)
    const { unmount } = renderRoute('/')
    const banner = await screen.findByText(/Daily model spend cap reached/)
    expect(banner).toHaveTextContent(
      `Daily model spend cap reached: $1.004500 of $1.00. Documents that need a model call fail until it resets at ${formatDateTime('2026-11-25T00:00:00Z')}; retry them after that.`,
    )
    unmount()

    responses['/spend'] = { body: spend(false) }
    renderRoute('/')
    await screen.findByRole('link', { name: 'invoice.pdf' })
    expect(screen.queryByText(/Daily model spend cap reached/)).not.toBeInTheDocument()
  })

  test('polls only while a document is still processing', () => {
    const interval = documentsQuery().refetchInterval as (query: unknown) => number | false
    const withData = (data: DocumentListItem[]) => ({ state: { data } })
    const running = [doc({ status: 'extracted' }), doc({ status: 'done' })]
    const settled = [doc({ status: 'needs_review' }), doc({ status: 'failed' })]
    expect(interval(withData(running))).toBe(PROCESSING_POLL_MS)
    expect(interval(withData(settled))).toBe(false)
    expect(interval({ state: { data: undefined } })).toBe(false)
  })
})
