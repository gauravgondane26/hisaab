import { screen, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { renderRoute, stubApi } from './test/render'

const doc = {
  id: '6f1c2d3e-0000-4000-8000-000000000001',
  filename: 'invoice-001.pdf',
  content_type: 'application/pdf',
  doc_type: 'gst_invoice',
  status: 'needs_review',
  created_at: '2026-11-19T10:30:00Z',
}

describe('app shell', () => {
  test('queue lists documents with status and links to the viewer', async () => {
    stubApi({ '/documents': { body: [doc] } })
    renderRoute('/')

    expect(screen.getByRole('link', { name: 'Hisaab' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Queue' })).toHaveClass('active')
    const link = await screen.findByRole('link', { name: 'invoice-001.pdf' })
    expect(link).toHaveAttribute('href', `/documents/${doc.id}`)
    const row = link.closest('tr')!
    expect(within(row).getByText('needs review')).toHaveClass('badge-warning')
  })

  test('queue shows an empty state', async () => {
    stubApi({ '/documents': { body: [] } })
    renderRoute('/')
    expect(await screen.findByText('No documents yet.')).toBeInTheDocument()
  })

  test('document page shows the document from the typed client', async () => {
    stubApi({ [`/documents/${doc.id}`]: { body: { ...doc, final_fields: [] } } })
    renderRoute(`/documents/${doc.id}`)
    expect(await screen.findByRole('heading', { name: 'invoice-001.pdf' })).toBeInTheDocument()
    expect(screen.getByText('0 fields')).toBeInTheDocument()
  })

  test('an API error shows the status, not a blank page', async () => {
    stubApi({})
    renderRoute(`/documents/${doc.id}`)
    expect(await screen.findByRole('alert')).toHaveTextContent('Couldn’t load the document (HTTP 404).')
  })

  test('eval runs page lists runs with accuracy and cost', async () => {
    stubApi({
      '/eval/runs': {
        body: [
          {
            id: 43,
            config_name: 'cascade-0.7',
            dataset: 'synthetic-heavy-heldout',
            git_sha: 'abc123',
            created_at: '2026-11-19T12:00:00Z',
            document_count: 20,
            total_cost_usd: '0.202000',
            cost_per_document_usd: '0.010100',
            scalar_accuracy: { hits: 39, total: 40 },
            document_accuracy: { hits: 0, total: 0 },
          },
        ],
      },
    })
    renderRoute('/eval')
    expect(await screen.findByText('cascade-0.7')).toBeInTheDocument()
    expect(screen.getByText('97.5% (39/40)')).toBeInTheDocument()
    expect(screen.getByText('0.010100')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Eval runs' })).toHaveClass('active')
  })

  test('unknown routes show not found', () => {
    renderRoute('/nope')
    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })
})
