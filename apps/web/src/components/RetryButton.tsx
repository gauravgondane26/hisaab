import { useQuery } from '@tanstack/react-query'
import { errorMessage } from '../api/client'
import { spendQuery } from '../api/queries'
import { useRetryDocument } from '../api/retry'
import { CAPPED_HINT } from '../documents'

/**
 * Retry a failed document from its failed step. Disabled while the daily spend cap holds:
 * the retry would only fail again at the first model call. A refusal shows the API's reason.
 */
type Props = { documentId: string; filename: string; className: string }

export default function RetryButton({ documentId, filename, className }: Props) {
  const retry = useRetryDocument(documentId)
  const capped = useQuery(spendQuery()).data?.capped === true
  return (
    <span className="retry">
      <button
        type="button"
        className={className}
        aria-label={`Retry ${filename}`} // a queue has one per failed row
        disabled={capped || retry.isPending}
        title={capped ? CAPPED_HINT : undefined}
        onClick={() => retry.mutate()}
      >
        {retry.isPending ? 'Retrying…' : 'Retry'}
      </button>
      {retry.isError ? (
        <span role="alert" className="retry-error">
          {errorMessage(retry.error)}
        </span>
      ) : null}
    </span>
  )
}
