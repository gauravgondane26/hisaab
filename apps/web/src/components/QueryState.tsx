import type { UseQueryResult } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { ApiError } from '../api/client'

type Props<T> = {
  query: UseQueryResult<T>
  label: string
  children: (data: T) => ReactNode
}

/** Loading and error states shared by every page; renders children once data arrives. */
export default function QueryState<T>({ query, label, children }: Props<T>) {
  if (query.isPending) {
    return <p className="muted">Loading {label}…</p>
  }
  if (query.isError) {
    const status = query.error instanceof ApiError ? ` (HTTP ${query.error.status})` : ''
    return (
      <p role="alert" className="error-text">
        Couldn’t load {label}{status}.
      </p>
    )
  }
  return children(query.data)
}
