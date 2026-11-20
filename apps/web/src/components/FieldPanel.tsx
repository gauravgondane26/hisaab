import { fieldLabel, formatValue, inReadingOrder, isMono, type FinalField } from '../fields'
import { formatConfidence } from '../format'
import type { FieldFocus } from './fieldFocus'

/** The final fields: value, confidence and the tier that produced each one. */
export default function FieldPanel({ fields, focus }: { fields: FinalField[]; focus: FieldFocus }) {
  const review = fields.filter((f) => f.needs_review).length
  return (
    <section className="field-panel" aria-label="Fields">
      <p className="muted">
        {review === 0 ? 'No fields need review.' : `${review} of ${fields.length} fields need review.`}
      </p>
      <div className="table-wrap">
        <table className="table fields-table">
          <thead>
            <tr>
              <th scope="col">Field</th>
              <th scope="col">Value</th>
              <th scope="col" className="num">Confidence</th>
              <th scope="col">Source</th>
            </tr>
          </thead>
          <tbody>
            {inReadingOrder(fields).map((field) => (
              <FieldRow key={field.field_name} field={field} focus={focus} />
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function FieldRow({ field, focus }: { field: FinalField; focus: FieldFocus }) {
  const name = field.field_name
  const value = formatValue(field)
  const classes = [field.needs_review ? 'row-review' : '', focus.active === name ? 'row-active' : '']
  return (
    <tr
      data-field={name}
      className={classes.join(' ').trim() || undefined}
      onMouseEnter={() => focus.hover(name)}
      onMouseLeave={() => focus.hover(null)}
    >
      <th scope="row">
        <button
          type="button"
          className="field-name"
          aria-pressed={focus.selected === name}
          onClick={() => focus.selectFromPanel(name)}
        >
          {fieldLabel(name)}
        </button>
        {field.needs_review ? <span className="badge badge-warning">review</span> : null}
      </th>
      <td className={isMono(name) ? 'mono field-value' : 'field-value'}>
        {value ?? <span className="muted">—</span>}
      </td>
      <td className="num">{formatConfidence(field.confidence ?? null)}</td>
      <td>
        <span className={`badge badge-tier-${field.accepted_from_tier}`}>{field.accepted_from_tier}</span>
      </td>
    </tr>
  )
}
