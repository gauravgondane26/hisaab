import { fireEvent, screen, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import type { components } from '../api/schema'
import { CAPPED_HINT } from '../documents'
import { renderRoute, stubApi } from '../test/render'

type Detail = components['schemas']['DocumentDetail']

const id = '6f1c2d3e-0000-4000-8000-000000000002'
const page = (number: number) => ({
  number,
  width: 2000,
  height: 4000,
  image_url: `/documents/${id}/pages/${number}`,
})

function detail(overrides: Partial<Detail>): Detail {
  return {
    id,
    filename: 'invoice-002.pdf',
    content_type: 'application/pdf',
    doc_type: 'gst_invoice',
    status: 'needs_review',
    created_at: '2026-11-20T09:00:00Z',
    pages: [page(1), page(2)],
    final_fields: [
      {
        field_name: 'grand_total',
        value: '1180.00',
        accepted_from_tier: 'strong',
        needs_review: true,
        confidence: '0.4500',
        bbox: { page: 2, x0: 200, y0: 1000, x1: 600, y1: 1200 },
      },
      {
        field_name: 'invoice_number',
        value: 'INV-7',
        accepted_from_tier: 'cheap',
        needs_review: false,
        confidence: '0.9100',
        bbox: { page: 1, x0: 100, y0: 400, x1: 500, y1: 480 },
      },
      {
        field_name: 'igst',
        value: '0.00',
        accepted_from_tier: 'human',
        needs_review: false,
        bbox: null,
      },
    ],
    ...overrides,
  }
}

function boxOf(field: string): HTMLElement {
  return document.querySelector(`.bbox[data-field="${field}"]`) as HTMLElement
}

describe('document viewer', () => {
  test('shows every page image from the API', async () => {
    stubApi({ [`/documents/${id}`]: { body: detail({}) } })
    renderRoute(`/documents/${id}`)

    const images = await screen.findAllByRole('img', { name: /Page/ })
    expect(images.map((img) => img.getAttribute('src'))).toEqual([
      `${window.location.origin}/api/documents/${id}/pages/1`,
      `${window.location.origin}/api/documents/${id}/pages/2`,
    ])
    expect(images[0]).toHaveAttribute('width', '2000')
  })

  test('draws each box on its page, scaled to the page size', async () => {
    stubApi({ [`/documents/${id}`]: { body: detail({}) } })
    renderRoute(`/documents/${id}`)
    await screen.findAllByRole('img', { name: /Page/ })

    const total = boxOf('grand_total')
    expect(total.parentElement).toContainElement(screen.getByRole('img', { name: 'Page 2' }))
    expect(total.style).toMatchObject({ left: '10%', top: '25%', width: '20%', height: '5%' })
    expect(total).toHaveClass('bbox-review')
    expect(boxOf('invoice_number')).not.toHaveClass('bbox-review')
    expect(boxOf('igst')).toBeNull() // not found in the OCR text
  })

  test('zoom changes the page width and stops at the limits', async () => {
    stubApi({ [`/documents/${id}`]: { body: detail({ pages: [page(1)] }) } })
    renderRoute(`/documents/${id}`)
    const pageBox = (await screen.findByRole('img', { name: 'Page 1' })).parentElement!
    const zoomIn = screen.getByRole('button', { name: 'Zoom in' })
    const fit = screen.getByRole('button', { name: 'Fit width' })

    expect(pageBox.style.width).toBe('100%')
    expect(fit).toBeDisabled()
    fireEvent.click(zoomIn)
    expect(pageBox.style.width).toBe('150%')
    expect(screen.getByText('150%')).toBeInTheDocument()
    fireEvent.click(zoomIn)
    fireEvent.click(zoomIn)
    expect(zoomIn).toBeDisabled()
    fireEvent.click(fit)
    expect(pageBox.style.width).toBe('100%')
    fireEvent.click(screen.getByRole('button', { name: 'Zoom out' }))
    fireEvent.click(screen.getByRole('button', { name: 'Zoom out' }))
    expect(screen.getByRole('button', { name: 'Zoom out' })).toBeDisabled()
    expect(pageBox.style.width).toBe('50%')
  })

  test('says pages are coming while the document is processing', async () => {
    const processing = detail({ status: 'uploaded', pages: [], final_fields: [] })
    stubApi({ [`/documents/${id}`]: { body: processing } })
    renderRoute(`/documents/${id}`)
    expect(await screen.findByText('Rendering pages…')).toBeInTheDocument()
  })
})

describe('field panel', () => {
  async function open() {
    stubApi({ [`/documents/${id}`]: { body: detail({}) } })
    renderRoute(`/documents/${id}`)
    return within(await screen.findByRole('region', { name: 'Fields' }))
  }
  const row = (panel: ReturnType<typeof within>, label: string) =>
    panel.getByRole('button', { name: label }).closest('tr')!

  test('lists fields in reading order with value, confidence and source tier', async () => {
    const panel = await open()
    const rows = panel.getAllByRole('row').slice(1)
    expect(rows.map((r) => within(r).getAllByRole('button')[0].textContent)).toEqual([
      'Invoice number',
      'IGST',
      'Grand total',
    ])
    expect(within(rows[2]).getByText('₹1,180.00')).toBeInTheDocument()
    expect(within(rows[2]).getByText('0.45')).toBeInTheDocument()
    expect(within(rows[2]).getByText('strong')).toHaveClass('badge-tier-strong')
    expect(within(rows[2]).getByText('review')).toBeInTheDocument()
    expect(rows[2]).toHaveClass('row-review')
    expect(within(rows[1]).getByText('human')).toBeInTheDocument()
    expect(within(rows[1]).getByText('—')).toBeInTheDocument() // a human value has no confidence
    expect(panel.getByText('1 of 3 fields need review.')).toBeInTheDocument()
  })

  test('hovering a field highlights its box, and hovering a box highlights its field', async () => {
    const panel = await open()
    const totalRow = row(panel, 'Grand total')

    fireEvent.mouseEnter(totalRow)
    expect(boxOf('grand_total')).toHaveClass('bbox-active')
    fireEvent.mouseLeave(totalRow)
    expect(boxOf('grand_total')).not.toHaveClass('bbox-active')

    fireEvent.mouseEnter(boxOf('invoice_number'))
    expect(row(panel, 'Invoice number')).toHaveClass('row-active')
    fireEvent.mouseLeave(boxOf('invoice_number'))
    expect(row(panel, 'Invoice number')).not.toHaveClass('row-active')
  })

  test('selecting a field keeps its box highlighted; selecting again clears it', async () => {
    const panel = await open()
    const button = panel.getByRole('button', { name: 'Grand total' })

    fireEvent.click(button)
    expect(button).toHaveAttribute('aria-pressed', 'true')
    expect(boxOf('grand_total')).toHaveClass('bbox-active')
    fireEvent.click(button)
    expect(button).toHaveAttribute('aria-pressed', 'false')
    expect(boxOf('grand_total')).not.toHaveClass('bbox-active')
  })

  test('clicking a box selects its field', async () => {
    const panel = await open()
    fireEvent.click(boxOf('invoice_number'))
    expect(panel.getByRole('button', { name: 'Invoice number' })).toHaveAttribute('aria-pressed', 'true')
    expect(row(panel, 'Invoice number')).toHaveClass('row-active')
  })
})

describe('failed document', () => {
  const failed = detail({
    status: 'failed',
    final_fields: [],
    failed_step: 'extract',
    failure_reason: 'TransientLLMError: gpt-6-luna: Connection error.',
  })
  const resumed = detail({ status: 'ocr_done', final_fields: [] })
  const spend = (capped: boolean) => ({
    day: '2026-11-24',
    spent_usd: capped ? '1.004500' : '0.250000',
    cap_usd: '1.00',
    capped,
    resets_at: '2026-11-25T00:00:00Z',
  })

  test('shows the failed step and reason, and retries from that step', async () => {
    const responses: Parameters<typeof stubApi>[0] = {
      [`/documents/${id}`]: { body: failed },
      '/spend': { body: spend(false) },
    }
    const fetch = stubApi(responses)
    renderRoute(`/documents/${id}`)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Extraction failed. TransientLLMError: gpt-6-luna: Connection error.',
    )
    expect(screen.getByText(/finished steps are kept/)).toBeInTheDocument()

    responses[`POST /documents/${id}/retry`] = { status: 202, body: resumed }
    responses[`/documents/${id}`] = { body: resumed }
    fireEvent.click(screen.getByRole('button', { name: 'Retry invoice-002.pdf' }))

    expect(await screen.findByText('ocr done')).toBeInTheDocument() // back to processing
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.getByText('Extracting fields…')).toBeInTheDocument()
    const post = fetch.mock.calls.map(([r]) => r).find((r) => r.method === 'POST')!
    expect(new URL(post.url).pathname).toBe(`/api/documents/${id}/retry`)
  })

  test('a refused retry shows the API reason', async () => {
    stubApi({
      [`/documents/${id}`]: { body: failed },
      [`POST /documents/${id}/retry`]: {
        status: 409,
        body: { detail: 'the document is being processed' },
      },
    })
    renderRoute(`/documents/${id}`)

    fireEvent.click(await screen.findByRole('button', { name: 'Retry invoice-002.pdf' }))
    expect(await screen.findByText('the document is being processed')).toBeInTheDocument()
  })

  test('retry waits while the daily spend cap holds, and the banner says why', async () => {
    stubApi({ [`/documents/${id}`]: { body: failed }, '/spend': { body: spend(true) } })
    renderRoute(`/documents/${id}`)

    expect(await screen.findByText(/Daily model spend cap reached: \$1\.004500 of \$1\.00\./)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry invoice-002.pdf' })).toBeDisabled()
    expect(screen.getByText(CAPPED_HINT)).toBeInTheDocument()
  })
})
