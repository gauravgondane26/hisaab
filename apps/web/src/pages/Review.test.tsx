import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import type { components } from '../api/schema'
import { renderRoute, stubApi } from '../test/render'

type Detail = components['schemas']['DocumentDetail']
type Field = components['schemas']['FinalFieldOut']

const id = '6f1c2d3e-0000-4000-8000-000000000003'
const path = `/documents/${id}`

function field(overrides: Partial<Field> & Pick<Field, 'field_name'>): Field {
  return {
    value: 'x',
    accepted_from_tier: 'cheap',
    needs_review: false,
    confidence: '0.9000',
    bbox: null,
    ...overrides,
  }
}

function detail(fields: Field[]): Detail {
  return {
    id,
    filename: 'invoice-003.pdf',
    content_type: 'application/pdf',
    doc_type: 'gst_invoice',
    status: 'needs_review',
    created_at: '2026-11-20T09:00:00Z',
    pages: [],
    final_fields: fields,
  }
}

const start = () => [
  field({ field_name: 'invoice_number', value: 'INV-9' }),
  field({ field_name: 'buyer_name', value: 'Ks!= & Sons', needs_review: true, confidence: '0.4000' }),
  field({ field_name: 'grand_total', value: '1180.00', needs_review: true, confidence: '0.3000' }),
]

function deferred() {
  let resolve!: () => void
  const promise = new Promise<void>((r) => (resolve = r))
  return { promise, resolve }
}

async function open(responses: Parameters<typeof stubApi>[0]) {
  responses[path] ??= { body: detail(start()) }
  const fetch = stubApi(responses) // the same object, so a test can change it later
  renderRoute(path)
  const panel = within(await screen.findByRole('region', { name: 'Fields' }))
  const row = (label: string) => panel.getByRole('button', { name: label }).closest('tr')!
  const sent = async (method: string) => {
    const request = fetch.mock.calls.map(([r]) => r).find((r) => r.method === method)
    return request ? { path: new URL(request.url).pathname, body: await request.clone().json() } : null
  }
  return { panel, row, sent, fetch }
}

describe('edit and accept', () => {
  test('editing saves the typed value and shows it as human before the API answers', async () => {
    const hold = deferred()
    const { panel, row, sent } = await open({
      [`POST ${path}/corrections`]: { status: 201, body: {}, delay: hold.promise },
    })

    fireEvent.click(panel.getByRole('button', { name: 'Edit Buyer name' }))
    const input = panel.getByRole('textbox', { name: 'Buyer name value' })
    expect(input).toHaveFocus()
    expect(input).toHaveValue('Ks!= & Sons')
    fireEvent.change(input, { target: { value: 'Kale & Sons' } })
    fireEvent.submit(input)

    // Optimistic: shown while the API is still holding its answer, as a human value.
    expect(await within(row('Buyer name')).findByText('Kale & Sons')).toBeInTheDocument()
    expect(within(row('Buyer name')).getByText('human')).toBeInTheDocument()
    expect(within(row('Buyer name')).queryByText('review')).not.toBeInTheDocument()
    expect(await sent('POST')).toEqual({
      path: `/api${path}/corrections`,
      body: { field_name: 'buyer_name', value: 'Kale & Sons' },
    })
    hold.resolve()
  })

  test('a rejected correction puts the old value back and shows why', async () => {
    const { panel, row } = await open({
      [`POST ${path}/corrections`]: { status: 422, body: { detail: 'grand_total: not an amount' } },
    })

    fireEvent.click(panel.getByRole('button', { name: 'Edit Grand total' }))
    const input = panel.getByRole('textbox', { name: 'Grand total value' })
    fireEvent.change(input, { target: { value: 'twelve' } })
    fireEvent.submit(input)

    const alert = await within(row('Grand total')).findByRole('alert')
    expect(alert).toHaveTextContent('grand_total: not an amount')
    expect(within(row('Grand total')).getByText('₹1,180.00')).toBeInTheDocument()
    expect(within(row('Grand total')).getByText('review')).toBeInTheDocument()
    expect(within(row('Grand total')).getByText('cheap')).toBeInTheDocument()
  })

  test('Escape cancels an edit without saving', async () => {
    const { panel, fetch } = await open({})
    fireEvent.click(panel.getByRole('button', { name: 'Edit Invoice number' }))
    const input = panel.getByRole('textbox', { name: 'Invoice number value' })
    fireEvent.change(input, { target: { value: 'INV-10' } })
    fireEvent.keyDown(input, { key: 'Escape' })

    expect(panel.queryByRole('textbox')).not.toBeInTheDocument()
    expect(panel.getByText('INV-9')).toBeInTheDocument()
    expect(fetch.mock.calls.some(([r]) => r.method === 'POST')).toBe(false)
  })

  test('accepting clears the review flag right away and sends the field', async () => {
    const hold = deferred()
    const { panel, row, sent } = await open({
      [`POST ${path}/accept`]: { body: detail(start()), delay: hold.promise },
    })

    fireEvent.click(panel.getByRole('button', { name: 'Accept Grand total' }))

    await waitFor(() =>
      expect(within(row('Grand total')).queryByText('review')).not.toBeInTheDocument(),
    )
    expect(within(row('Grand total')).getByText('cheap')).toBeInTheDocument() // tier kept
    expect(await sent('POST')).toEqual({
      path: `/api${path}/accept`,
      body: { field_names: ['grand_total'] },
    })
    hold.resolve()
  })

  test('after a save the panel shows what the server stored', async () => {
    const responses: Parameters<typeof stubApi>[0] = {
      [`POST ${path}/corrections`]: { status: 201, body: {} },
    }
    const { panel, row } = await open(responses)
    // The server canonicalises "₹1,200" to "1200.00".
    responses[path] = {
      body: detail(
        start().map((f) =>
          f.field_name === 'grand_total'
            ? { ...f, value: '1200.00', accepted_from_tier: 'human', needs_review: false, confidence: null }
            : f,
        ),
      ),
    }

    fireEvent.click(panel.getByRole('button', { name: 'Edit Grand total' }))
    const input = panel.getByRole('textbox', { name: 'Grand total value' })
    fireEvent.change(input, { target: { value: '₹1,200' } })
    fireEvent.submit(input)

    await waitFor(() => expect(within(row('Grand total')).getByText('₹1,200.00')).toBeInTheDocument())
  })
})

describe('keyboard shortcuts', () => {
  test('j/k move between fields, n jumps to the next field needing review', async () => {
    const { panel } = await open({})
    const pressed = () =>
      panel.getAllByRole('button', { pressed: true }).map((b) => b.textContent)

    fireEvent.keyDown(window, { key: 'j' })
    expect(pressed()).toEqual(['Invoice number'])
    fireEvent.keyDown(window, { key: 'n' })
    expect(pressed()).toEqual(['Buyer name'])
    fireEvent.keyDown(window, { key: 'n' })
    expect(pressed()).toEqual(['Grand total'])
    fireEvent.keyDown(window, { key: 'n' }) // wraps around
    expect(pressed()).toEqual(['Buyer name'])
    fireEvent.keyDown(window, { key: 'k' })
    expect(pressed()).toEqual(['Invoice number'])
  })

  test('a accepts the selected field and moves to the next one needing review', async () => {
    const hold = deferred()
    const { panel, row, sent } = await open({
      [`POST ${path}/accept`]: { body: detail(start()), delay: hold.promise },
    })

    fireEvent.keyDown(window, { key: 'n' })
    fireEvent.keyDown(window, { key: 'a' })

    await waitFor(() =>
      expect(within(row('Buyer name')).queryByText('review')).not.toBeInTheDocument(),
    )
    expect(panel.getByRole('button', { name: 'Grand total', pressed: true })).toBeInTheDocument()
    expect((await sent('POST'))?.body).toEqual({ field_names: ['buyer_name'] })
    hold.resolve()
  })

  test('e edits the selected field, and shortcuts are ignored while typing', async () => {
    const { panel } = await open({})
    fireEvent.keyDown(window, { key: 'j' })
    fireEvent.keyDown(window, { key: 'e' })

    const input = panel.getByRole('textbox', { name: 'Invoice number value' })
    fireEvent.keyDown(input, { key: 'j' })
    expect(panel.getByRole('button', { name: 'Invoice number', pressed: true })).toBeInTheDocument()
    expect(panel.getByRole('textbox')).toBe(input)
  })
})
