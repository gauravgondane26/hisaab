import type { components } from './api/schema'

export type FieldName = components['schemas']['CorrectionIn']['field_name']
export type FinalField = components['schemas']['FinalFieldOut']

// Invoice reading order, as in hisaab_schemas.api.FieldName.
export const FIELD_ORDER = [
  'invoice_number',
  'invoice_date',
  'seller_name',
  'seller_gstin',
  'buyer_name',
  'buyer_gstin',
  'taxable_total',
  'cgst',
  'sgst',
  'igst',
  'grand_total',
  'line_items',
] as const satisfies readonly FieldName[]

// hisaab_schemas.invoice.AMOUNT_FIELDS
const AMOUNTS = new Set<string>(['taxable_total', 'cgst', 'sgst', 'igst', 'grand_total'])
// Shown in mono: identifiers, dates and amounts.
const MONO = new Set<string>([...AMOUNTS, 'invoice_number', 'invoice_date', 'seller_gstin', 'buyer_gstin'])

const ACRONYMS = new Set(['gstin', 'cgst', 'sgst', 'igst'])

/** "seller_gstin" -> "Seller GSTIN" */
export function fieldLabel(name: string): string {
  const words = name.split('_').map((w) => (ACRONYMS.has(w) ? w.toUpperCase() : w))
  const label = words.join(' ')
  return label.charAt(0).toUpperCase() + label.slice(1)
}

export function isMono(name: string): boolean {
  return MONO.has(name)
}

/** Indian digit grouping on the Decimal string itself, so no float rounding: 558444.83 -> 5,58,444.83 */
export function formatAmount(value: string): string {
  // Only the canonical form; a value the reviewer just typed shows as typed until saved.
  if (!/^-?\d+(\.\d+)?$/.test(value)) return value
  const [whole, fraction] = value.split('.')
  const sign = whole.startsWith('-') ? '-' : ''
  const digits = sign ? whole.slice(1) : whole
  const last3 = digits.slice(-3)
  const rest = digits.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',')
  return `${sign}₹${rest ? `${rest},${last3}` : last3}${fraction !== undefined ? `.${fraction}` : ''}`
}

/** How a final value reads in the panel; null when there is no value. */
export function formatValue(field: FinalField): string | null {
  if (field.value === null || field.value === '') return null
  if (field.field_name === 'line_items') {
    try {
      const items: unknown = JSON.parse(field.value)
      if (Array.isArray(items)) return `${items.length} line item${items.length === 1 ? '' : 's'}`
    } catch {
      // fall through to the raw value
    }
  }
  if (AMOUNTS.has(field.field_name)) return formatAmount(field.value)
  return field.value
}

/** Fields in invoice reading order; names the API adds later go last. */
export function inReadingOrder(fields: FinalField[]): FinalField[] {
  const rank = (name: string) => {
    const i = (FIELD_ORDER as readonly string[]).indexOf(name)
    return i === -1 ? FIELD_ORDER.length : i
  }
  return [...fields].sort((a, b) => rank(a.field_name) - rank(b.field_name))
}
