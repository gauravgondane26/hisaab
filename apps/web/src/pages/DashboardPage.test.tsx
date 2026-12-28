import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, test, vi } from 'vitest'
import { run } from '../test/fixtures'
import { renderRoute, stubApi } from '../test/render'

afterEach(() => vi.unstubAllGlobals())


const routing = {
  escalated_fields: { hits: 4, total: 240 },
  escalated_documents: { hits: 3, total: 20 },
  review_fields: { hits: 1, total: 240 },
  review_documents: { hits: 1, total: 20 },
  wrong_unflagged: 0,
}

const cascadeFields = [
  { field_name: 'invoice_number', correct: { hits: 20, total: 20 }, escalated: 1, needs_review: 0, wrong_unflagged: 0 },
  { field_name: 'buyer_name', correct: { hits: 19, total: 20 }, escalated: 2, needs_review: 1, wrong_unflagged: 0 },
]
const cheapFields = [
  { field_name: 'invoice_number', correct: { hits: 20, total: 20 } },
  { field_name: 'buyer_name', correct: { hits: 9, total: 20 } },
]

const buckets = (counts: [number, number][]) =>
  ['0', '0.5', '0.6', '0.7', '0.8', '0.9'].map((low, i) => ({
    low,
    high: ['0.5', '0.6', '0.7', '0.8', '0.9', '1.0'][i],
    correct: { hits: counts[i][0], total: counts[i][1] },
  }))

const v1 = {
  datasets: ['synthetic-scan', 'synthetic-v1'],
  dataset: 'synthetic-v1',
  runs: [
    run(45, 'cascade-0.6', {
      routing,
      fields: cascadeFields,
      config: { name: 'cascade-0.6', threshold: '0.6' },
      calibration: buckets([[12, 86], [0, 0], [20, 33], [10, 16], [69, 73], [28, 32]]),
    }),
    run(30, 'cheap-only', { cost_per_document_usd: '0.000576', fields: cheapFields }),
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

    const table = await screen.findByRole('table', { name: 'Runs' })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows.map((r) => within(r).getByRole('rowheader').textContent)).toEqual([
      'cascade-0.6',
      'cheap-only',
    ])
    expect(within(rows[0]).getByText('5.0%')).toHaveAttribute('title', '1 of 20') // documents to review
    expect(within(rows[1]).getByText('$0.000576')).toBeInTheDocument()
    expect(within(rows[1]).getByText('—')).toBeInTheDocument() // single tier: no review
    // Both score 100%, so the cheaper run is the one-line answer.
    expect(screen.getByText(/Cheapest at the top accuracy/).parentElement).toHaveTextContent(
      'Cheapest at the top accuracy: cheap-only, 100% of fields right at $0.000576 per document.',
    )
    expect(screen.getByRole('tab', { name: 'Overview' })).toHaveAttribute('aria-selected', 'true')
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

  test('per-field accuracy shades each included config by accuracy', async () => {
    stubApi({ '/eval/dashboard': { body: v1 } })
    renderRoute('/dashboard?view=fields&hide=cheap-only')

    const heatmap = await screen.findByRole('table', { name: /Per-field accuracy of each included config/ })
    const headers = within(heatmap).getAllByRole('columnheader').map((h) => h.textContent)
    expect(headers).toEqual(['Field', 'cascade-0.6']) // cheap-only is hidden
    const buyer = within(heatmap).getByRole('row', { name: /Buyer name/ })
    const cell = within(buyer).getByText('95.0%')
    expect(cell).toHaveClass('heat-1') // the 95–99% bin
    expect(cell).toHaveAttribute(
      'title',
      'Buyer name, cascade-0.6: 19 of 20 correct; escalated 2, sent to review 1, wrong and not flagged 0',
    )
    expect(within(heatmap).getByText('100%')).toHaveClass('heat-0')
    expect(screen.getByRole('list', { name: 'Accuracy shading' })).toBeInTheDocument()
  })

  test('the cost and accuracy chart plots the included runs and rings the knee', async () => {
    stubApi({ '/eval/dashboard': { body: v1 } })
    const { container } = renderRoute('/dashboard')

    const chart = await screen.findByRole('group', { name: 'Cost per document against field accuracy' })
    // Both fixtures score 100%, so the cheaper one (cheap-only) is the knee until it is hidden.
    const cheap = within(chart).getByLabelText(/^cheap-only: 100.0% \(220\/220\) field accuracy at \$0.000576/)
    expect(cheap.getAttribute('aria-label')).toMatch(/the knee$/)
    expect(within(chart).getByLabelText(/^cascade-0.6: .*5.0% \(1\/20\) documents to review$/)).toBeInTheDocument()
    expect(container.querySelectorAll('.chart-knee')).toHaveLength(1)

    fireEvent.focus(cheap)
    expect(container.querySelector('.chart-tooltip')).toHaveTextContent('$0.000576 per document')
    fireEvent.blur(cheap)
    expect(container.querySelector('.chart-tooltip')).toBeNull()

    fireEvent.click(screen.getByRole('checkbox', { name: 'cheap-only' }))
    await waitFor(() => expect(within(chart).queryByLabelText(/^cheap-only:/)).toBeNull())
    expect(within(chart).getByLabelText(/^cascade-0.6: .*the knee$/)).toBeInTheDocument()
  })

  test('the calibration chart shows a run’s buckets against the diagonal', async () => {
    stubApi({ '/eval/dashboard': { body: v1 } })
    const { container } = renderRoute('/dashboard?view=calibration')

    const chart = await screen.findByRole('group', { name: /^Calibration of cascade-0.6/ })
    expect(within(chart).getByLabelText('Confidence 0.8–0.9: 69 of 73 fields correct (94.5%)')).toBeInTheDocument()
    expect(within(chart).getByLabelText('Confidence 0.5–0.6: no fields')).toBeInTheDocument()
    expect(within(chart).getByText('threshold 0.6')).toBeInTheDocument()
    expect(container.querySelectorAll('.cal-bar')).toHaveLength(5) // the empty bucket draws no bar

    const table = screen.getByRole('table', { name: 'Calibration buckets of cascade-0.6' })
    expect(within(table).getByRole('row', { name: /Below 0.5/ })).toHaveTextContent('14.0% (12/86)')

    fireEvent.change(screen.getByRole('combobox', { name: 'Run' }), { target: { value: 'cheap-only' } })
    expect(await screen.findByRole('group', { name: /^Calibration of cheap-only/ })).toBeInTheDocument()
    expect(screen.queryByText(/^threshold/)).toBeNull() // single tier: no escalation threshold
  })

  test('escalation and review rates per config, with what slips through', async () => {
    const lineSum = { field_name: 'line_items_sum', correct: { hits: 10, total: 20 } } // scored, not routed
    stubApi({
      '/eval/dashboard': {
        body: { ...v1, runs: [v1.runs[0], { ...v1.runs[1], fields: [...cheapFields, lineSum] }] },
      },
    })
    renderRoute('/dashboard?view=routing')

    const table = await screen.findByRole('table', { name: 'Escalation and review rates per config' })
    const cascade = within(table).getByRole('row', { name: /cascade-0.6/ })
    expect(cascade).toHaveTextContent('1.7% (4/240)') // fields escalated
    expect(cascade).toHaveTextContent('15.0% (3/20)') // documents escalated
    expect(cascade).toHaveTextContent('5.0% (1/20)') // documents to review
    const cheap = within(table).getByRole('row', { name: /cheap-only/ })
    expect(within(cheap).getAllByText('—')).toHaveLength(4) // single tier: nothing routed
    expect(within(cheap).getByText('11')).toBeInTheDocument() // 11 wrong buyer names, none flagged
  })

  test('the dataset split puts one config side by side on every dataset', async () => {
    const scanRuns = [run(31, 'cheap-only', { dataset: 'synthetic-scan', fields: cheapFields })]
    stubApi({
      '/eval/dashboard': { body: v1 },
      '/eval/dashboard?dataset=synthetic-v1': { body: v1 },
      '/eval/dashboard?dataset=synthetic-scan': { body: { ...scan, runs: scanRuns } },
    })
    renderRoute('/dashboard?view=datasets')

    const split = await screen.findByRole('table', { name: 'Per-field accuracy of cheap-only on each dataset' })
    expect(within(split).getByRole('columnheader', { name: 'Synthetic' })).toHaveAttribute('colspan', '2')
    expect(within(split).getAllByText('45.0%')).toHaveLength(2) // buyer name on both sets
    expect(screen.getByText(/No public or real invoices have an eval run yet/)).toBeInTheDocument()

    fireEvent.change(screen.getByRole('combobox', { name: 'Config' }), { target: { value: 'cascade-0.6' } })
    const cascade = await screen.findByRole('table', { name: 'Per-field accuracy of cascade-0.6 on each dataset' })
    const row = within(cascade).getByRole('row', { name: /Buyer name/ })
    expect(within(row).getByText('95.0%')).toBeInTheDocument() // synthetic-v1
    expect(within(row).getByText('—')).toBeInTheDocument() // no cascade-0.6 run on synthetic-scan
  })

  test('tab buttons show one part at a time and keep it in the URL', async () => {
    stubApi({
      '/eval/dashboard': { body: v1 },
      '/eval/dashboard?dataset=synthetic-scan': { body: scan },
    })
    renderRoute('/dashboard')

    await screen.findByRole('table', { name: 'Runs' })
    expect(screen.queryByRole('table', { name: 'Escalation and review rates per config' })).toBeNull()

    fireEvent.click(screen.getByRole('tab', { name: 'Escalation and review' }))
    expect(await screen.findByRole('table', { name: 'Escalation and review rates per config' })).toBeInTheDocument()
    expect(screen.queryByRole('table', { name: 'Runs' })).toBeNull()
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', 'tab-routing')

    // Arrow keys move between parts (ARIA tabs), wrapping at the ends.
    fireEvent.keyDown(screen.getByRole('tab', { name: 'Escalation and review' }), { key: 'ArrowRight' })
    expect(await screen.findByRole('table', { name: /Per-field accuracy of each included config/ })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Per-field accuracy' })).toHaveFocus()
    fireEvent.keyDown(screen.getByRole('tab', { name: 'Per-field accuracy' }), { key: 'End' })
    expect(screen.getByRole('tab', { name: 'Across datasets' })).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(screen.getByRole('tab', { name: 'Across datasets' }), { key: 'ArrowRight' })
    expect(screen.getByRole('tab', { name: 'Overview' })).toHaveAttribute('aria-selected', 'true')

    // Switching dataset keeps the part on screen.
    fireEvent.click(screen.getByRole('tab', { name: 'Calibration' }))
    fireEvent.change(screen.getByRole('combobox', { name: 'Dataset' }), { target: { value: 'synthetic-scan' } })
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Dataset' })).toHaveValue('synthetic-scan'))
    expect(screen.getByRole('tab', { name: 'Calibration' })).toHaveAttribute('aria-selected', 'true')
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
