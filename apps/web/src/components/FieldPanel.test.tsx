import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { documentQuery } from '../api/queries'
import type { components } from '../api/schema'
import { stubApi } from '../test/render'
import FieldPanel from './FieldPanel'
import { useFieldFocus } from './fieldFocus'

type Detail = components['schemas']['DocumentDetail']
type Field = components['schemas']['FinalFieldOut']

const id = '00000000-0000-4000-8000-0000000000b1'
const path = `/documents/${id}`

const fields = (): Field[] => [
  {
    field_name: 'buyer_name',
    value: 'Kale & Sons',
    accepted_from_tier: 'cheap',
    needs_review: false,
    confidence: '0.9000',
  },
  {
    field_name: 'igst',
    value: '0.00',
    accepted_from_tier: 'cheap',
    needs_review: true,
    confidence: '0.5000',
  },
  {
    field_name: 'line_items',
    value: '[{"description":"Chair"}]',
    accepted_from_tier: 'strong',
    needs_review: true,
    confidence: '0.4000',
  },
]

const detail = (): Detail => ({
  id,
  filename: 'b.pdf',
  content_type: 'application/pdf',
  doc_type: 'gst_invoice',
  status: 'needs_review',
  created_at: '2026-11-20T09:00:00Z',
  pages: [],
  final_fields: fields(),
})

/** The panel as the document page uses it: fields from the cached detail, real focus state. */
function Harness() {
  const { data } = useQuery(documentQuery(id))
  const focus = useFieldFocus()
  return data ? <FieldPanel documentId={id} fields={data.final_fields} focus={focus} /> : null
}

function renderPanel(responses: Parameters<typeof stubApi>[0] = {}) {
  responses[path] ??= { body: detail() }
  const fetch = stubApi(responses)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  client.setQueryData(documentQuery(id).queryKey, detail())
  render(
    <QueryClientProvider client={client}>
      <Harness />
    </QueryClientProvider>,
  )
  const row = (label: string) => screen.getByRole('button', { name: label }).closest('tr')!
  const posted = async () => {
    const request = fetch.mock.calls.map(([r]) => r).find((r) => r.method === 'POST')
    return request ? request.clone().json() : undefined
  }
  return { row, posted }
}

describe('FieldPanel', () => {
  test('line items edit as JSON: Enter is a newline, Ctrl+Enter saves', async () => {
    const { posted } = renderPanel({ [`POST ${path}/corrections`]: { status: 201, body: {} } })
    fireEvent.click(screen.getByRole('button', { name: 'Edit Line items' }))

    const box = screen.getByRole('textbox', { name: 'Line items value' })
    expect(box.tagName).toBe('TEXTAREA')
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(screen.getByRole('textbox', { name: 'Line items value' })).toBeInTheDocument()

    fireEvent.change(box, { target: { value: '[]' } })
    fireEvent.keyDown(box, { key: 'Enter', ctrlKey: true })

    await waitFor(async () =>
      expect(await posted()).toEqual({ field_name: 'line_items', value: '[]' }),
    )
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  })

  test('saving a blank value clears the field (sends null)', async () => {
    const { posted } = renderPanel({ [`POST ${path}/corrections`]: { status: 201, body: {} } })
    fireEvent.click(screen.getByRole('button', { name: 'Edit IGST' }))
    const input = screen.getByRole('textbox', { name: 'IGST value' })
    fireEvent.change(input, { target: { value: '   ' } })
    fireEvent.submit(input)

    await waitFor(async () => expect(await posted()).toEqual({ field_name: 'igst', value: null }))
  })

  test('a refused accept puts the flag back, and the next try clears the message', async () => {
    const responses: Parameters<typeof stubApi>[0] = {
      [`POST ${path}/accept`]: {
        status: 422,
        body: { detail: 'igst: not an amount; correct it instead' },
      },
    }
    const { row } = renderPanel(responses)

    fireEvent.click(screen.getByRole('button', { name: 'Accept IGST' }))
    const alert = await within(row('IGST')).findByRole('alert')
    expect(alert).toHaveTextContent('igst: not an amount; correct it instead')
    expect(within(row('IGST')).getByText('review')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Edit IGST' }))
    expect(within(row('IGST')).queryByRole('alert')).not.toBeInTheDocument()
  })

  test('a save is announced to screen readers', async () => {
    renderPanel({ [`POST ${path}/corrections`]: { status: 201, body: {} } })
    fireEvent.click(screen.getByRole('button', { name: 'Edit Buyer name' }))
    const input = screen.getByRole('textbox', { name: 'Buyer name value' })
    fireEvent.change(input, { target: { value: 'Kale and Sons' } })
    fireEvent.submit(input)

    const announced = () => screen.getAllByRole('status').map((s) => s.textContent)
    await waitFor(() => expect(announced()).toContain('Saved Buyer name.'))
  })

  test('Enter edits the selected field; shortcuts stay off while editing', () => {
    renderPanel()
    fireEvent.keyDown(window, { key: 'j' })
    fireEvent.keyDown(window, { key: 'Enter' })
    const input = screen.getByRole('textbox', { name: 'Buyer name value' })
    expect(input).toHaveFocus()

    fireEvent.keyDown(window, { key: 'j' }) // not from an input, but an edit is open
    expect(screen.getByRole('button', { name: 'Buyer name', pressed: true })).toBeInTheDocument()
    fireEvent.keyDown(input, { key: 'Escape' })
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  })

  test('the edit input carries the field name and no autocomplete', () => {
    renderPanel()
    fireEvent.click(screen.getByRole('button', { name: 'Edit Buyer name' }))
    const input = screen.getByRole('textbox', { name: 'Buyer name value' })
    expect(input).toHaveAttribute('name', 'buyer_name')
    expect(input).toHaveAttribute('autocomplete', 'off')
  })
})
