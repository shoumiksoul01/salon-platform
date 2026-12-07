import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { getReviewOptions } from '../../api/bookFlow'
import type { ReviewOptions } from '../../api/bookFlow'
import { CheckoutError, confirmBooking } from '../../api/checkout'
import { useAuth } from '../../auth/useAuth'
import { useBookingFormat } from '../../hooks/useBookingFormat'
import { Badge, Button } from '../ui'
import MessageBubble, { TypingDots } from './MessageBubble'
import type { BookedInfo, BookingChoice } from './useAssistant'
import type { FindStep } from './useAssistant'
import styles from './FindFlow.module.css'

// The last part of the find flow: a summary the customer must confirm, then the booking.
// The price comes from the server (the same call as the booking page). Booking goes through
// the normal booking call, with the customer's own login, and only as "pay at shop".

interface BookStepProps {
  booking: BookingChoice
  jump: (step: FindStep) => void
  finish: (booked: BookedInfo) => void
  onNavigate: () => void // closes the chat when a link is opened
}

interface Outcome {
  request: object
  data: ReviewOptions | null | 'failed' // null = shop not found, 'failed' = the call failed
}

export default function BookStep({ booking, jump, finish, onNavigate }: BookStepProps) {
  const { t } = useTranslation('assistant')
  const format = useBookingFormat()
  const auth = useAuth()

  const [attempt, setAttempt] = useState(0)
  const [outcome, setOutcome] = useState<Outcome | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [problem, setProblem] = useState<'slot_taken' | 'failed' | null>(null)

  // One object per question to the server, so a late answer to an old question is ignored.
  const request = useMemo(() => ({ booking, attempt }), [booking, attempt])

  useEffect(() => {
    let cancelled = false
    getReviewOptions(booking.shopId, booking.serviceIds, booking.startsAt, booking.staffId)
      .then((data) => {
        if (!cancelled) setOutcome({ request, data })
      })
      .catch(() => {
        if (!cancelled) setOutcome({ request, data: 'failed' })
      })
    return () => {
      cancelled = true
    }
  }, [request, booking])

  async function confirm() {
    setSubmitting(true)
    setProblem(null)
    try {
      const receipt = await confirmBooking({
        shop_id: booking.shopId,
        service_ids: booking.serviceIds,
        staff_id: booking.staffId,
        starts_at: booking.startsAt,
        // The server uses the customer's profile for these; they are not asked again here.
        customer_name: auth.user?.full_name ?? '',
        customer_phone: '',
        notes: '',
        payment_mode: 'pay_at_shop',
        payment_method: 'pay_at_shop',
      })
      finish({
        bookingId: receipt.booking_id,
        shopName: receipt.shop_name,
        startsAt: receipt.starts_at,
        pending: receipt.status === 'pending',
      })
    } catch (error) {
      setProblem(error instanceof CheckoutError && error.code === 'slot_taken' ? 'slot_taken' : 'failed')
      setSubmitting(false)
    }
  }

  if (outcome === null || outcome.request !== request) {
    return (
      <MessageBubble>
        {t('flow.book.loading')} <TypingDots />
      </MessageBubble>
    )
  }

  if (outcome.data === 'failed') {
    return (
      <>
        <MessageBubble>{t('flow.book.error')}</MessageBubble>
        <div>
          <Button variant="secondary" onClick={() => setAttempt((n) => n + 1)}>
            {t('flow.retry')}
          </Button>
        </div>
      </>
    )
  }

  const review = outcome.data
  if (review === null) {
    return (
      <>
        <MessageBubble>{t('flow.book.gone')}</MessageBubble>
        <div>
          <Button variant="secondary" onClick={() => jump('results')}>
            {t('flow.book.another')}
          </Button>
        </div>
      </>
    )
  }

  // Shops that do not take "pay at shop" are booked on their own page, never here.
  if (!review.allowed_payment_modes.includes('pay_at_shop')) {
    return (
      <>
        <MessageBubble>{t('flow.book.shopPageOnly')}</MessageBubble>
        <div className={styles.chips}>
          <Link className={styles.linkButton} to={`/shops/${review.shop_id}`} onClick={onNavigate}>
            {t('flow.book.openShop')}
          </Link>
          <Button variant="secondary" onClick={() => jump('results')}>
            {t('flow.book.another')}
          </Button>
        </div>
      </>
    )
  }

  const offer = review.offer

  return (
    <>
      <article className={styles.card} aria-label={t('flow.book.summary')}>
        <div className={styles.cardBody}>
          <h3 className={styles.cardTitle}>{review.shop_name}</h3>
          <p className={styles.meta}>{review.shop_address}</p>
          <p className={styles.meta}>
            {format.dateTime(review.starts_at)} · {review.staff_name ?? t('flow.book.anyone')}
          </p>

          <ul className={styles.serviceList}>
            {review.services.map((service) => (
              <li key={service.id}>
                <span>{service.name}</span>
                <span>{format.money(service.price_poisha)}</span>
              </li>
            ))}
            {offer && (
              <li>
                <span>{t('flow.book.offer', { title: offer.title })}</span>
                <span>−{format.money(offer.discount_poisha)}</span>
              </li>
            )}
          </ul>
          <p className={styles.total}>
            <span>{t('flow.card.total')}</span>
            <strong>{format.money(review.total_poisha)}</strong>
          </p>

          <div className={styles.badges}>
            <Badge variant="neutral">{t('flow.book.payAtShopBadge')}</Badge>
          </div>
          <p className={styles.note}>{t('flow.book.payAtShop')}</p>
          {review.requires_booking_approval && <p className={styles.note}>{t('flow.book.approval')}</p>}
        </div>
      </article>

      {auth.status === 'loading' && <MessageBubble>{t('flow.book.checkingLogin')}</MessageBubble>}

      {auth.status === 'signedOut' && (
        <>
          <MessageBubble>{t('flow.book.loginNeeded')}</MessageBubble>
          <div className={styles.chips}>
            <Link className={styles.linkButton} to="/login" onClick={onNavigate}>
              {t('flow.book.login')}
            </Link>
            <Button variant="secondary" onClick={() => jump('results')}>
              {t('flow.book.another')}
            </Button>
          </div>
        </>
      )}

      {auth.status === 'signedIn' && auth.user?.role !== 'customer' && (
        <>
          <MessageBubble>{t('flow.book.customersOnly')}</MessageBubble>
          <div>
            <Button variant="secondary" onClick={() => jump('results')}>
              {t('flow.book.another')}
            </Button>
          </div>
        </>
      )}

      {auth.status === 'signedIn' && auth.user?.role === 'customer' && (
        <>
          {problem === 'slot_taken' && (
            <MessageBubble>
              <span role="alert">{t('flow.book.slotTaken')}</span>
            </MessageBubble>
          )}
          {problem === 'failed' && (
            <MessageBubble>
              <span role="alert">{t('flow.book.failed')}</span>
            </MessageBubble>
          )}
          <div className={styles.chips}>
            {problem === 'slot_taken' ? (
              <Button onClick={() => jump('results')}>{t('flow.book.showOther')}</Button>
            ) : (
              <>
                <Button loading={submitting} onClick={() => void confirm()}>
                  {problem === 'failed' ? t('flow.retry') : t('flow.book.confirm')}
                </Button>
                <Button variant="secondary" disabled={submitting} onClick={() => jump('results')}>
                  {t('flow.book.another')}
                </Button>
              </>
            )}
          </div>
        </>
      )}
    </>
  )
}

// The screen after a successful booking.
interface DoneStepProps {
  booked: BookedInfo
  onRestart: () => void // book another: starts the questions again
  onAsk: () => void // opens the question path
  onNavigate: () => void
}

export function DoneStep({ booked, onRestart, onAsk, onNavigate }: DoneStepProps) {
  const { t } = useTranslation('assistant')
  const format = useBookingFormat()
  const params = { shop: booked.shopName, when: format.dateTime(booked.startsAt) }

  return (
    <>
      <MessageBubble>
        <strong>{booked.pending ? t('flow.done.titlePending') : t('flow.done.title')}</strong>
        <br />
        {booked.pending ? t('flow.done.pending', params) : t('flow.done.confirmed', params)}
      </MessageBubble>
      <div className={styles.chips}>
        <Link className={styles.linkButton} to={`/booking/${booked.bookingId}/receipt`} onClick={onNavigate}>
          {t('flow.done.receipt')}
        </Link>
        <Button variant="secondary" onClick={onRestart}>
          {t('flow.done.again')}
        </Button>
        <Button variant="secondary" onClick={onAsk}>
          {t('flow.done.ask')}
        </Button>
      </div>
    </>
  )
}
