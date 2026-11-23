import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, test, vi } from 'vitest'
import type { DashboardRun } from '../dashboard'
import { renderRoute, stubApi } from '../test/render'

afterEach(() => vi.unstubAllGlobals())

function run(id: number, config: string, extra: Partial<DashboardRun> = {}): DashboardRun {
  return {
    id,
    config_name: config,
    dataset: 'synthetic-v1',
    git_sha: 'abc123',
    created_at: '2026-11-23T10:00:00Z',
    document_count: 20,
    total_cost_usd: '0.027820',
    cost_per_document_usd: '0.001391',
    scalar_accuracy: { hits: 220, total: 220 },
    document_accuracy: { hits: 20, total: 20 },
    config: { name: config },
    cost_by_tier: null,
    routing: null,
    fields: [],
    calibration: [],
    ...extra,
  }
}

const routing = {
  escalated_fields: { hits: 4, total: 240 },
  escalated_documents: { hits: 3, total: 20 },
  review_fields: { hits: 1, total: 240 },
  review_documents: { hits: 1, total: 20 },
  wrong_unflagged: 0,
}

const v1 = {
  datasets: ['synthetic-scan', 'synthetic-v1'],
  dataset: 'synthetic-v1',
  runs: [
    run(45, 'cascade-0.6', { routing }),
    run(30, 'cheap-only', { cost_per_document_usd: '0.000576' }),
  ],
}

const scan = {
  datasets: v1.datasets,
  dataset: 'synthetic-scan',
  runs: [run(48, 'cascade-0.6', { dataset: 'synthetic-scan', git_sha: 'a6695c2-dirty', routing })],
}

describe('dashboard', () => {
  test('shows the latest run of each config on the default dataset', async () => {
    stubApi({ '/eval/dashboard': { body: v1 } })
    renderRoute('/dashboard')

    const table = await screen.findByRole('table')
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows.map((r) => within(r).getByRole('rowheader').textContent)).toEqual([
      'cascade-0.6',
      'cheap-only',
    ])
    expect(within(rows[0]).getByText('5.0% (1/20)')).toBeInTheDocument() // documents to review
    expect(within(rows[1]).getByText('$0.000576')).toBeInTheDocument()
    expect(within(rows[1]).getByText('—')).toBeInTheDocument() // single tier: no review
    expect(screen.getByRole('combobox', { name: 'Dataset' })).toHaveValue('synthetic-v1')
    expect(screen.getByText('Comparing 2 of 2')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Dashboard' })).toHaveClass('active')
  })

  test('picking a dataset loads its runs', async () => {
    const fetch = stubApi({
      '/eval/dashboard': { body: v1 },
      '/eval/dashboard?dataset=synthetic-scan': { body: scan },
    })
    renderRoute('/dashboard')

    fireEvent.change(await screen.findByRole('combobox', { name: 'Dataset' }), {
      target: { value: 'synthetic-scan' },
    })

    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: 'Dataset' })).toHaveValue('synthetic-scan'),
    )
    expect(screen.getByText('Comparing 1 of 1')).toBeInTheDocument()
    expect(screen.getByText('dirty')).toBeInTheDocument() // run 48's -dirty SHA is flagged
    const urls = fetch.mock.calls.map(([request]) => new URL(request.url))
    expect(urls[urls.length - 1].searchParams.get('dataset')).toBe('synthetic-scan')
  })

  test('unchecking a run leaves it out and keeps that in the URL', async () => {
    stubApi({ '/eval/dashboard?dataset=synthetic-v1': { body: v1 } })
    renderRoute('/dashboard?dataset=synthetic-v1&hide=cheap-only')

    const cheap = await screen.findByRole('checkbox', { name: 'cheap-only' })
    expect(cheap).not.toBeChecked()
    expect(screen.getByText('Comparing 1 of 2')).toBeInTheDocument()

    fireEvent.click(cheap)
    expect(await screen.findByText('Comparing 2 of 2')).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'cheap-only' })).toBeChecked()

    fireEvent.click(screen.getByRole('checkbox', { name: 'cascade-0.6' }))
    expect(await screen.findByText('Comparing 1 of 2')).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'cascade-0.6' })).not.toBeChecked()
  })

  test('an unknown dataset and an empty history each get a plain message', async () => {
    stubApi({ '/eval/dashboard': { body: { datasets: [], dataset: null, runs: [] } } })
    renderRoute('/dashboard')
    expect(await screen.findByText(/No eval runs yet/)).toBeInTheDocument()
  })

  test('a dataset with no runs offers the default', async () => {
    stubApi({ '/eval/dashboard?dataset=nope': { status: 404, body: { detail: 'no eval runs on that dataset' } } })
    renderRoute('/dashboard?dataset=nope')
    expect(await screen.findByRole('link', { name: 'Show the default dataset' })).toHaveAttribute(
      'href',
      '/dashboard',
    )
  })
})
