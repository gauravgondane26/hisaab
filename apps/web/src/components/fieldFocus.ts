import { useState } from 'react'

/** Which field the reviewer is pointing at (hover) or has picked (select), shared by the
 * page viewer and the field panel so each can highlight and reveal the other's element. */
export type FieldFocus = {
  active: string | null // hovered, else selected
  selected: string | null
  hover: (field: string | null) => void
  selectFromPanel: (field: string) => void // toggles
  selectFromPage: (field: string) => void // toggles
  select: (field: string) => void // keyboard: always selects, reveals both sides
}

function reveal(selector: string) {
  const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  document
    .querySelector(selector)
    // jsdom has no scrollIntoView
    ?.scrollIntoView?.({ block: 'nearest', inline: 'nearest', behavior: reduce ? 'auto' : 'smooth' })
}

export function useFieldFocus(): FieldFocus {
  const [hovered, setHovered] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)

  function select(field: string, revealIn: string) {
    const next = selected === field ? null : field
    setSelected(next)
    if (next) reveal(`${revealIn} [data-field="${next}"]`)
  }

  return {
    active: hovered ?? selected,
    selected,
    hover: setHovered,
    selectFromPanel: (field) => select(field, '.viewer'),
    selectFromPage: (field) => select(field, '.field-panel'),
    select: (field) => {
      setSelected(field)
      reveal(`.field-panel [data-field="${field}"]`)
      reveal(`.viewer [data-field="${field}"]`)
    },
  }
}
