import { describe, expect, test } from 'vitest'
import { fieldLabel, formatAmount, formatValue, inReadingOrder, type FinalField } from './fields'

const field = (field_name: FinalField['field_name'], value: string | null): FinalField => ({
  field_name,
  value,
  accepted_from_tier: 'cheap',
  needs_review: false,
})

describe('fields', () => {
  test('labels read like the invoice', () => {
    expect(fieldLabel('seller_gstin')).toBe('Seller GSTIN')
    expect(fieldLabel('igst')).toBe('IGST')
    expect(fieldLabel('taxable_total')).toBe('Taxable total')
  })

  test('amounts use Indian grouping without float rounding', () => {
    expect(formatAmount('558444.83')).toBe('₹5,58,444.83')
    expect(formatAmount('12345678901234.99')).toBe('₹1,23,45,67,89,01,234.99')
    expect(formatAmount('999.00')).toBe('₹999.00')
    expect(formatAmount('-1180.50')).toBe('-₹1,180.50')
  })

  test('values: amounts formatted, line items counted, empty is null', () => {
    expect(formatValue(field('grand_total', '714809.00'))).toBe('₹7,14,809.00')
    expect(formatValue(field('line_items', '[{"a":1},{"a":2}]'))).toBe('2 line items')
    expect(formatValue(field('line_items', '[{"a":1}]'))).toBe('1 line item')
    expect(formatValue(field('buyer_name', 'Kale & Sons'))).toBe('Kale & Sons')
    expect(formatValue(field('igst', null))).toBeNull()
  })

  test('reading order follows the invoice, not the alphabet', () => {
    const sorted = inReadingOrder([
      field('grand_total', '1'),
      field('buyer_name', 'b'),
      field('invoice_number', 'i'),
    ])
    expect(sorted.map((f) => f.field_name)).toEqual(['invoice_number', 'buyer_name', 'grand_total'])
  })
})
