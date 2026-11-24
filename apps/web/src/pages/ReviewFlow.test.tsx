import { fireEvent, screen, waitFor } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import type { components } from '../api/schema'
import type { DocumentListItem } from '../documents'
import { renderRoute, stubApi } from '../test/render'

type Detail = components['schemas']['DocumentDetail']

const ids = {
  current: '00000000-0000-4000-8000-0000000000a1',
  next: '00000000-0000-4000-8000-0000000000a2',
  later: '00000000-0000-4000-8000-0000000000a3',
  done: '00000000-0000-4000-8000-0000000000a4',
}

function item(id: string, filename: string, status: string): DocumentListItem {
  return {
    id,
    filename,
    content_type: 'application/pdf',
    doc_type: 'gst_invoice',
    status,
    created_at: '2026-11-20T09:00:00Z',
    field_count: 12,
    review_count: status === 'needs_review' ? 1 : 0,
    min_confidence: '0.5000',
  }
}

// As the API sends it: review first, lowest confidence first.
const list = [
  item(ids.current, 'current.pdf', 'needs_review'),
  item(ids.next, 'next.pdf', 'needs_review'),
  item(ids.later, 'later.pdf', 'needs_review'),
  item(ids.done, 'done.pdf', 'done'),
]

function detail(id: string, filename: string, status: string): Detail {
  return {
    ...item(id, filename, status),
    pages: [],
    final_fields: [
      {
        field_name: 'grand_total',
        value: '100.00',
        accepted_from_tier: 'cheap',
        needs_review: status === 'needs_review',
        confidence: '0.5000',
        bbox: null,
      },
    ],
  }
}

describe('next document needing review', () => {
  test('the document page links to the next one, skipping itself', async () => {
    stubApi({
      '/documents': { body: list },
      [`/documents/${ids.current}`]: { body: detail(ids.current, 'current.pdf', 'needs_review') },
    })
    renderRoute(`/documents/${ids.current}`)

    const next = await screen.findByRole('link', { name: 'Next to review: next.pdf →' })
    expect(next).toHaveAttribute('href', `/documents/${ids.next}`)
  })

  test('following it opens that document', async () => {
    stubApi({
      '/documents': { body: list },
      [`/documents/${ids.current}`]: { body: detail(ids.current, 'current.pdf', 'needs_review') },
      [`/documents/${ids.next}`]: { body: detail(ids.next, 'next.pdf', 'needs_review') },
    })
    renderRoute(`/documents/${ids.current}`)

    fireEvent.click(await screen.findByRole('link', { name: /Next to review/ }))

    expect(await screen.findByRole('heading', { name: 'next.pdf' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Next to review: current.pdf →' })).toBeInTheDocument()
  })

  test('a finished document says so and still offers the next one', async () => {
    stubApi({
      '/documents': { body: list.slice(1) },
      [`/documents/${ids.current}`]: { body: detail(ids.current, 'current.pdf', 'done') },
    })
    renderRoute(`/documents/${ids.current}`)

    expect(await screen.findByText('All fields reviewed.')).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'Next to review: next.pdf →' })).toBeInTheDocument()
  })

  test('when nothing else needs review it says so', async () => {
    stubApi({
      '/documents': { body: [list[0], list[3]] },
      [`/documents/${ids.current}`]: { body: detail(ids.current, 'current.pdf', 'needs_review') },
    })
    renderRoute(`/documents/${ids.current}`)
    expect(await screen.findByText('No other documents need review.')).toBeInTheDocument()
  })

  test('the queue offers to start with the first one', async () => {
    stubApi({ '/documents': { body: list } })
    renderRoute('/')
    const start = await screen.findByRole('link', { name: 'Start reviewing: current.pdf →' })
    expect(start).toHaveAttribute('href', `/documents/${ids.current}`)
  })
})

describe('states', () => {
  test('loading is announced', async () => {
    stubApi({ '/documents': { body: [] } })
    renderRoute('/')
    expect(screen.getByText('Loading documents…')).toHaveAttribute('role', 'status')
    await screen.findByText('No documents yet. Upload an invoice to start.')
  })

  test('an API failure shows the reason and Try again recovers', async () => {
    const responses: Parameters<typeof stubApi>[0] = {
      '/documents': { status: 500, body: { detail: 'database unavailable' } },
    }
    stubApi(responses)
    renderRoute('/')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Couldn’t load documents: database unavailable.')

    responses['/documents'] = { body: list }
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
    expect(screen.getByRole('link', { name: 'current.pdf' })).toBeInTheDocument()
  })

  test('a failed document says which step failed and why', async () => {
    stubApi({
      '/documents': { body: list },
      [`/documents/${ids.done}`]: {
        body: {
          ...detail(ids.done, 'done.pdf', 'failed'),
          final_fields: [],
          failed_step: 'ocr',
          failure_reason: 'PdfiumError: Failed to load document (PDFium: Data format error).',
        },
      },
    })
    renderRoute(`/documents/${ids.done}`)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'OCR failed. PdfiumError: Failed to load document (PDFium: Data format error).',
    )
  })
})
