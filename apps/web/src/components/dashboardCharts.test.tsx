import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { run } from '../test/fixtures'
import AccuracyHeatmap from './AccuracyHeatmap'
import CalibrationChart from './CalibrationChart'
import CostAccuracyChart from './CostAccuracyChart'
import RoutingRates from './RoutingRates'

const emptyBuckets = ['0', '0.5', '0.6', '0.7', '0.8', '0.9'].map((low, i) => ({
  low,
  high: ['0.5', '0.6', '0.7', '0.8', '0.9', '1.0'][i],
  correct: { hits: 0, total: 0 },
}))

const routing = {
  escalated_fields: { hits: 0, total: 0 },
  escalated_documents: { hits: 0, total: 0 },
  review_fields: { hits: 0, total: 0 },
  review_documents: { hits: 0, total: 0 },
  wrong_unflagged: 0,
}

describe('AccuracyHeatmap', () => {
  test('a column without a run shows dashes, and only scored checks get rows', () => {
    const scored = run(1, 'cheap-only', {
      fields: [
        { field_name: 'grand_total', correct: { hits: 16, total: 20 } },
        { field_name: 'igst', correct: { hits: 0, total: 0 } },
      ],
    })
    render(
      <AccuracyHeatmap
        caption="grid"
        columns={[
          { key: 'a', header: 'synthetic-v1', run: scored },
          { key: 'b', header: 'synthetic-heldout', run: undefined },
        ]}
      />,
    )
    const rows = screen.getAllByRole('row').slice(1)
    expect(rows.map((r) => within(r).getByRole('rowheader').textContent)).toEqual(['IGST', 'Grand total'])
    const grand = within(rows[1]).getAllByRole('cell')
    expect(grand[0]).toHaveTextContent('80.0%')
    expect(grand[0]).toHaveClass('heat-2') // 80–94%
    expect(grand[1]).toHaveTextContent('—') // no run on that dataset
    const igst = within(rows[0]).getAllByRole('cell')[0]
    expect(igst).toHaveTextContent('—') // scored on nothing: not a 0% cell
    expect(igst.className).not.toMatch(/heat-\d/)
  })
})

describe('CostAccuracyChart', () => {
  test('nothing to plot says so', () => {
    render(<CostAccuracyChart runs={[run(1, 'cheap-only', { cost_per_document_usd: '0.000000' })]} />)
    expect(screen.getByText('No runs to plot.')).toBeInTheDocument() // a zero cost has no place on a log axis
  })

  test('a single run is its own knee', () => {
    render(<CostAccuracyChart runs={[run(1, 'cheap-only')]} />)
    expect(screen.getByLabelText(/^cheap-only: .*; the knee$/)).toBeInTheDocument()
  })
})

describe('CalibrationChart', () => {
  test('a run with no confident fields draws no bars', () => {
    const { container } = render(<CalibrationChart runs={[run(1, 'strong-only', { calibration: emptyBuckets })]} />)
    expect(container.querySelectorAll('.cal-bar')).toHaveLength(0)
    expect(screen.getAllByText('no fields')).toHaveLength(6)
  })

  test('the picked run falls back to the first cascade once it is no longer included', () => {
    const cheap = run(1, 'cheap-only', { calibration: emptyBuckets })
    const cascade = run(2, 'cascade-0.7', { calibration: emptyBuckets, routing })
    const { rerender } = render(<CalibrationChart runs={[cheap, cascade]} />)
    expect(screen.getByRole('combobox', { name: 'Run' })).toHaveValue('cascade-0.7')
    fireEvent.change(screen.getByRole('combobox', { name: 'Run' }), { target: { value: 'cheap-only' } })
    expect(screen.getByRole('group', { name: /^Calibration of cheap-only/ })).toBeInTheDocument()

    rerender(<CalibrationChart runs={[cascade]} />) // cheap-only unchecked in the run picker
    expect(screen.getByRole('group', { name: /^Calibration of cascade-0.7/ })).toBeInTheDocument()
  })
})

describe('RoutingRates', () => {
  test('no runs, and a cascade with nothing routed', () => {
    const { rerender } = render(<RoutingRates runs={[]} />)
    expect(screen.getByText('No runs to show.')).toBeInTheDocument()

    rerender(<RoutingRates runs={[run(1, 'cascade-0.6', { routing })]} />)
    const row = screen.getByRole('row', { name: /cascade-0.6/ })
    expect(within(row).getAllByText('—')).toHaveLength(4) // 0 of 0 is no rate, not 0%
    expect(row.querySelectorAll('.rate-fill')[0]).toHaveStyle({ width: '0%' })
  })
})
