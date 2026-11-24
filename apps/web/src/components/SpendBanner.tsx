import { useQuery } from '@tanstack/react-query'
import { spendQuery } from '../api/queries'
import { formatDateTime } from '../format'

/**
 * Says so on every page while the daily model spend cap is reached (GET /spend). Nothing
 * otherwise, including when the spend can't be read: the cap is enforced by the worker either
 * way, and failed documents carry their own reason.
 */
export default function SpendBanner() {
  const { data } = useQuery(spendQuery())
  if (!data?.capped) return null
  return (
    <p role="status" className="state-banner state-banner-warning spend-banner">
      Daily model spend cap reached: ${data.spent_usd} of ${data.cap_usd}. Documents that need a
      model call fail until it resets at {formatDateTime(data.resets_at)}; retry them after that.
    </p>
  )
}
