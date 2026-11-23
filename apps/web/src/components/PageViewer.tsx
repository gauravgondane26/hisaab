import { useState } from 'react'
import { API_BASE } from '../api/client'
import type { components } from '../api/schema'
import { fieldLabel } from '../fields'
import type { FieldFocus } from './fieldFocus'

type Page = components['schemas']['PageOut']
type Field = components['schemas']['FinalFieldOut']

// Multiples of "fit to width".
const ZOOM_LEVELS = [0.5, 0.75, 1, 1.5, 2, 3]
const FIT = ZOOM_LEVELS.indexOf(1)

/** Rendered pages, stacked, with each field's box drawn where it was read. */
type Props = { pages: Page[]; fields: Field[]; focus: FieldFocus }

export default function PageViewer({ pages, fields, focus }: Props) {
  const [level, setLevel] = useState(FIT)
  const zoom = ZOOM_LEVELS[level]

  return (
    <section className="viewer" aria-label="Document pages">
      <div className="viewer-toolbar" role="toolbar" aria-label="Zoom">
        <button
          type="button"
          className="button-secondary"
          aria-label="Zoom out"
          disabled={level === 0}
          onClick={() => setLevel(level - 1)}
        >
          −
        </button>
        <output className="num viewer-zoom" aria-live="polite">
          {Math.round(zoom * 100)}%
        </output>
        <button
          type="button"
          className="button-secondary"
          aria-label="Zoom in"
          disabled={level === ZOOM_LEVELS.length - 1}
          onClick={() => setLevel(level + 1)}
        >
          +
        </button>
        <button
          type="button"
          className="button-secondary"
          disabled={level === FIT}
          onClick={() => setLevel(FIT)}
        >
          Fit width
        </button>
      </div>
      <div className="viewer-scroll">
        {pages.map((page) => (
          <div key={page.number} className="viewer-page" style={{ width: `${zoom * 100}%` }}>
            <img
              src={`${API_BASE}${page.image_url}`}
              width={page.width}
              height={page.height}
              alt={`Page ${page.number}`}
              // The first page is what the reviewer sees; later ones load as they scroll in.
              loading={page.number === 1 ? 'eager' : 'lazy'}
              fetchPriority={page.number === 1 ? 'high' : 'auto'}
            />
            {fields.map((field) =>
              field.bbox?.page === page.number ? (
                <Box key={field.field_name} field={field} box={field.bbox} page={page} focus={focus} />
              ) : null,
            )}
          </div>
        ))}
      </div>
    </section>
  )
}

type BBox = components['schemas']['BBox']

type BoxProps = { field: Field; box: BBox; page: Page; focus: FieldFocus }

// Mouse shortcut only: the field panel is the keyboard path to the same fields.
function Box({ field, box, page, focus }: BoxProps) {
  const name = field.field_name
  const pct = (value: number, of: number) => `${(value / of) * 100}%`
  const classes = ['bbox', field.needs_review ? 'bbox-review' : '', focus.active === name ? 'bbox-active' : '']
  return (
    <button
      type="button"
      tabIndex={-1}
      className={classes.join(' ').trim()}
      data-field={name}
      title={fieldLabel(name)}
      aria-hidden="true"
      onMouseEnter={() => focus.hover(name)}
      onMouseLeave={() => focus.hover(null)}
      onClick={() => focus.selectFromPage(name)}
      style={{
        left: pct(box.x0, page.width),
        top: pct(box.y0, page.height),
        width: pct(box.x1 - box.x0, page.width),
        height: pct(box.y1 - box.y0, page.height),
      }}
    />
  )
}
