import type { UseQueryResult } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { ApiError, errorMessage } from '../api/client'

type Props<T> = {
  query: UseQueryResult<T>
  label: string
  /** Shown instead of the error when the API answers 404. */
  notFound?: ReactNode
  children: (data: T) => ReactNode
}

/** Loading and error states shared by every page; renders children once data arrives. */
export default function QueryState<T>({ query, label, notFound, children }: Props<T>) {
  if (query.isPending) {
    return (
      <p role="status" className="muted">
        Loading {label}…
      </p>
    )
  }
  if (query.isError) {
    if (notFound && query.error instanceof ApiError && query.error.status === 404) {
      return <>{notFound}</>
    }
    return (
      <div role="alert" className="state-error">
        <p className="error-text">
          Couldn’t load {label}: {errorMessage(query.error)}.
        </p>
        <button
          type="button"
          className="button-secondary"
          disabled={query.isFetching}
          onClick={() => void query.refetch()}
        >
          {query.isFetching ? 'Retrying…' : 'Try again'}
        </button>
      </div>
    )
  }
  return children(query.data)
}
