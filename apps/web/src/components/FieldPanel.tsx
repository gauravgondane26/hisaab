import { useEffect, useRef, useState, type FormEvent } from 'react'
import { errorMessage } from '../api/client'
import { useAcceptFields, useCorrectField } from '../api/review'
import {
  fieldLabel,
  formatValue,
  inReadingOrder,
  isMono,
  type FieldName,
  type FinalField,
} from '../fields'
import { formatConfidence } from '../format'
import type { FieldFocus } from './fieldFocus'

type Props = { documentId: string; fields: FinalField[]; focus: FieldFocus }

/** The final fields: value, confidence and source tier, with edit and accept. */
export default function FieldPanel({ documentId, fields, focus }: Props) {
  const ordered = inReadingOrder(fields)
  const review = fields.filter((f) => f.needs_review).length
  const [editing, setEditing] = useState<FieldName | null>(null)
  const [errors, setErrors] = useState<Partial<Record<FieldName, string>>>({})
  const [announcement, setAnnouncement] = useState('')
  const correct = useCorrectField(documentId)
  const accept = useAcceptFields(documentId)

  const failed = (field: FieldName) => (error: unknown) =>
    setErrors((current) => ({ ...current, [field]: errorMessage(error) }))
  const clearError = (field: FieldName) =>
    setErrors((current) => {
      const next = { ...current }
      delete next[field]
      return next
    })

  function startEdit(field: FieldName) {
    clearError(field)
    focus.select(field)
    setEditing(field)
  }

  function save(field: FieldName, draft: string) {
    setEditing(null)
    clearError(field)
    // Blank clears an optional field; the API rejects blanks for required ones.
    correct.mutate(
      { field, value: draft.trim() === '' ? null : draft },
      { onError: failed(field), onSuccess: () => setAnnouncement(`Saved ${fieldLabel(field)}.`) },
    )
  }

  function acceptField(field: FieldName) {
    clearError(field)
    accept.mutate(
      [field],
      { onError: failed(field), onSuccess: () => setAnnouncement(`Accepted ${fieldLabel(field)}.`) },
    )
  }

  // Keyboard shortcuts. The handler is read through a ref so the listener is added once.
  const shortcuts = useRef<(event: KeyboardEvent) => void>(() => {})
  useEffect(() => {
    shortcuts.current = (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey || editing) return
      // With nothing focused the target is the window, which has no closest().
      const target = event.target instanceof Element ? event.target : document.body
      if (target.closest('input, textarea, select, [contenteditable="true"]')) return
      const index = ordered.findIndex((f) => f.field_name === focus.selected)
      const current = index === -1 ? null : ordered[index]
      const nextReview = () =>
        [...ordered.slice(index + 1), ...ordered.slice(0, index + 1)].find((f) => f.needs_review)

      let handled = true
      if (event.key === 'j') {
        focus.select(ordered[Math.min(index + 1, ordered.length - 1)].field_name)
      } else if (event.key === 'k') {
        focus.select(ordered[Math.max(index - 1, 0)].field_name)
      } else if (event.key === 'n') {
        const next = nextReview()
        if (next) focus.select(next.field_name)
      } else if (current && (event.key === 'e' || (event.key === 'Enter' && !target.closest('button, a')))) {
        startEdit(current.field_name)
      } else if (current?.needs_review && event.key === 'a') {
        acceptField(current.field_name)
        const next = nextReview()
        if (next && next.field_name !== current.field_name) focus.select(next.field_name)
      } else {
        handled = false
      }
      if (handled) event.preventDefault()
    }
  })
  useEffect(() => {
    const listener = (event: KeyboardEvent) => shortcuts.current(event)
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
  }, [])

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
              <th scope="col" className="num">Source · confidence</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {ordered.map((field) => (
              <FieldRow
                key={field.field_name}
                field={field}
                focus={focus}
                editing={editing === field.field_name}
                error={errors[field.field_name]}
                onEdit={() => startEdit(field.field_name)}
                onSave={(draft) => save(field.field_name, draft)}
                onCancel={() => setEditing(null)}
                onAccept={() => acceptField(field.field_name)}
              />
            ))}
          </tbody>
        </table>
      </div>
      <p role="status" className="visually-hidden">
        {announcement}
      </p>
      <p className="muted shortcuts">
        <kbd>j</kbd>/<kbd>k</kbd> next/previous field · <kbd>n</kbd> next to review · <kbd>e</kbd>{' '}
        edit · <kbd>a</kbd> accept · <kbd>Esc</kbd> cancel
      </p>
    </section>
  )
}

type RowProps = {
  field: FinalField
  focus: FieldFocus
  editing: boolean
  error: string | undefined
  onEdit: () => void
  onSave: (draft: string) => void
  onCancel: () => void
  onAccept: () => void
}

function FieldRow({ field, focus, editing, error, onEdit, onSave, onCancel, onAccept }: RowProps) {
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
      <td
        className={isMono(name) ? 'mono field-value' : 'field-value'}
        translate={isMono(name) ? 'no' : undefined}
        colSpan={editing ? 3 : 1}
      >
        {editing ? (
          <EditForm field={field} onSave={onSave} onCancel={onCancel} />
        ) : (
          (value ?? <span className="muted">—</span>)
        )}
        {error ? (
          <p role="alert" className="error-text field-error">
            {error}
          </p>
        ) : null}
      </td>
      {editing ? null : (
        <>
          <td className="num">
            <span className={`badge badge-tier-${field.accepted_from_tier}`}>{field.accepted_from_tier}</span>{' '}
            {formatConfidence(field.confidence ?? null)}
          </td>
          <td className="field-actions">
            <button type="button" className="button-link" onClick={onEdit}>
              Edit<span className="visually-hidden"> {fieldLabel(name)}</span>
            </button>
            {field.needs_review ? (
              <button type="button" className="button-link" onClick={onAccept}>
                Accept<span className="visually-hidden"> {fieldLabel(name)}</span>
              </button>
            ) : null}
          </td>
        </>
      )}
    </tr>
  )
}

type EditProps = { field: FinalField; onSave: (draft: string) => void; onCancel: () => void }

function EditForm({ field, onSave, onCancel }: EditProps) {
  const [draft, setDraft] = useState(field.value ?? '')
  const label = `${fieldLabel(field.field_name)} value`
  const multiline = field.field_name === 'line_items' // a JSON array of line items

  function submit(event: FormEvent) {
    event.preventDefault()
    onSave(draft)
  }

  return (
    <form
      className="edit-form"
      onSubmit={submit}
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          event.preventDefault()
          onCancel()
        }
        // In the JSON box, Enter is a newline; Ctrl/Cmd+Enter saves.
        if (multiline && event.key === 'Enter' && (event.ctrlKey || event.metaKey)) submit(event)
      }}
    >
      {multiline ? (
        <textarea
          name={field.field_name}
          aria-label={label}
          className="form-input mono"
          rows={6}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          autoFocus
          spellCheck={false}
        />
      ) : (
        <input
          name={field.field_name}
          aria-label={label}
          className={isMono(field.field_name) ? 'form-input mono' : 'form-input'}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          autoFocus
          autoComplete="off"
          spellCheck={false}
        />
      )}
      <div className="edit-actions">
        <button type="submit" className="button-primary">
          Save
        </button>
        <button type="button" className="button-secondary" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}
