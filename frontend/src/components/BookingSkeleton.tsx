import { Skeleton } from './ui'

// Shown while a booking step loads: blocks shaped like the cards that replace them.
export default function BookingSkeleton({ label }: { label: string }) {
  return (
    <div aria-busy="true" style={{ display: 'grid', gap: 'var(--space-4)' }}>
      <span role="status" aria-label={label} />
      <Skeleton width="50%" height="2rem" />
      <Skeleton height="12rem" />
      <Skeleton height="10rem" />
    </div>
  )
}
