import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import type { Suggestion } from '../../api/assistant'
import { useBookingFormat } from '../../hooks/useBookingFormat'
import { Badge } from '../ui'
import styles from './FindFlow.module.css'

interface SuggestionCardProps {
  item: Suggestion
  day: string // the Dhaka day the free times are for
  showDistance: boolean // only when the customer shared a location
  onNavigate: () => void // closes the chat when the customer opens the shop page
  // Part 6 passes this to make the times buttons. Without it they are plain text.
  onPickTime?: (startsAt: string, staffIds: string[]) => void
}

// One of the best shops for the customer's answers: what they asked for, the total price
// the server worked out, and the free times. A rating is shown only when the shop has reviews.
export default function SuggestionCard({ item, day, showDistance, onNavigate, onPickTime }: SuggestionCardProps) {
  const { t, i18n } = useTranslation('assistant')
  const format = useBookingFormat()
  const { shop } = item
  // Shops that do not take "pay at shop" are booked on their own page, not in the chat.
  const bookHere = onPickTime !== undefined && shop.allowed_payment_modes.includes('pay_at_shop')
  const number = new Intl.NumberFormat(i18n.language.startsWith('bn') ? 'bn-BD' : 'en-GB', {
    maximumFractionDigits: 1,
    minimumFractionDigits: 1,
  })

  return (
    <article className={styles.card} aria-label={shop.name}>
      {shop.cover_image_url ? (
        <img className={styles.cover} src={shop.cover_image_url} alt="" loading="lazy" />
      ) : (
        // No photo: a gold block with the first letter, so every card has the same shape.
        <div className={styles.coverPlaceholder} aria-hidden="true">
          {shop.name.trim().charAt(0).toUpperCase()}
        </div>
      )}
      <div className={styles.cardBody}>
        <h3 className={styles.cardTitle}>{shop.name}</h3>
        <p className={styles.meta}>
          {[
            shop.area,
            showDistance ? t('flow.card.distance', { km: number.format(shop.distance_km) }) : null,
            shop.review_count > 0
              ? t('flow.card.rating', { rating: number.format(shop.rating_average), reviews: shop.review_count })
              : null,
          ]
            .filter(Boolean)
            .join(' · ')}
        </p>

        <div className={styles.badges}>
          {shop.is_open_now && (
            <Badge variant="success">
              {shop.closes_at ? t('flow.card.openUntil', { time: shop.closes_at }) : t('flow.card.open')}
            </Badge>
          )}
          {item.has_offer && <Badge variant="info">{t('flow.card.offer')}</Badge>}
        </div>

        <ul className={styles.serviceList}>
          {item.services.map((service) => (
            <li key={service.id}>
              <span>{service.name}</span>
              <span>{format.money(service.price_poisha)}</span>
            </li>
          ))}
        </ul>
        <p className={styles.total}>
          <span>{t('flow.card.total')}</span>
          <strong>{format.money(item.total_poisha)}</strong>
        </p>

        <p className={styles.slotsLabel}>{t('flow.card.freeTimes', { day: format.day(day) })}</p>
        <ul className={styles.slots}>
          {item.slots.map((slot) => (
            <li key={slot.starts_at}>
              {bookHere ? (
                <button type="button" className={styles.slotButton} onClick={() => onPickTime?.(slot.starts_at, slot.staff_ids)}>
                  {format.time(slot.starts_at)}
                </button>
              ) : (
                <span className={styles.slot}>{format.time(slot.starts_at)}</span>
              )}
            </li>
          ))}
        </ul>
        {onPickTime && !bookHere && <p className={styles.note}>{t('flow.card.shopPageOnly')}</p>}

        <Link className={styles.viewShop} to={`/shops/${shop.id}`} onClick={onNavigate}>
          {t('flow.card.viewShop')}
        </Link>
      </div>
    </article>
  )
}
