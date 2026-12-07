import { useCallback } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Badge, Button, Card, EmptyState, ScissorsLoader, Skeleton } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { getShopDetails, type ShopDetails, type ShopOffer } from '../../api/shops'
import ShopMedia from './ShopMedia'
import StarRating from '../../components/StarRating'
import ServiceIcon from '../../components/ServiceIcon'
import { genderVariant } from './genderBadge'
import styles from './ShopDetailsPage.module.css'

const localeFor = (language: string) => (language.startsWith('bn') ? 'bn-BD' : 'en-GB')

// Opening hours are local shop times like "10:00". 1 January 2023 was a Sunday,
// so it is a safe date for turning a day number (0 = Sunday) into a weekday name.
function formatTime(time: string, locale: string): string {
  const [hours, minutes] = time.split(':').map(Number)
  return new Intl.DateTimeFormat(locale, {
    hour: 'numeric',
    minute: '2-digit',
    timeZone: 'UTC',
  }).format(new Date(Date.UTC(2023, 0, 1, hours, minutes)))
}

function weekdayName(day: number, locale: string): string {
  return new Intl.DateTimeFormat(locale, { weekday: 'long', timeZone: 'UTC' }).format(
    new Date(Date.UTC(2023, 0, 1 + day)),
  )
}

// Today's weekday (0 = Sunday) and the closing time if the shop is open right now, in Dhaka time.
// Worked out in the loader, not while rendering, so the page stays pure.
type ShopView = ShopDetails & { today: number; open_closes_at: string | null }

function withStatus(details: ShopDetails | null): ShopView | null {
  if (!details) return null
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Dhaka',
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date())
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? ''
  const today = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(get('weekday'))
  const minutes = Number(get('hour')) * 60 + Number(get('minute'))
  const row = details.working_hours.find((item) => item.day_of_week === today)
  let closesAt: string | null = null
  if (row && !row.is_closed && row.opens_at && row.closes_at) {
    const toMinutes = (time: string) => {
      const [h, m] = time.split(':').map(Number)
      return h * 60 + m
    }
    if (minutes >= toMinutes(row.opens_at) && minutes < toMinutes(row.closes_at)) {
      closesAt = row.closes_at
    }
  }
  return { ...details, today, open_closes_at: closesAt }
}

function Details({ shopId }: { shopId: string }) {
  const { t, i18n } = useTranslation('shopDetails')
  const locale = localeFor(i18n.language)
  const load = useCallback(() => getShopDetails(shopId).then(withStatus), [shopId])
  const { state, retry } = useAsync(load)

  if (state.status === 'loading') {
    return (
      <div className={styles.container} aria-busy="true">
        <span className={styles.visuallyHidden} role="status">
          {t('common:states.loading')}
        </span>
        <Skeleton height="4rem" />
        <div className={styles.skeletons}>
          <Skeleton height="10rem" />
          <Skeleton height="10rem" />
        </div>
        <ScissorsLoader />
      </div>
    )
  }

  if (state.status === 'error') {
    return (
      <div className={styles.container}>
        <EmptyState illustration
          title={t('error.title')}
          description={t('error.description')}
          action={
            <Button variant="secondary" onClick={retry}>
              {t('common:actions.retry')}
            </Button>
          }
        />
      </div>
    )
  }

  const details = state.data
  if (details === null) {
    return (
      <div className={styles.container}>
        <EmptyState illustration
          title={t('notFound.title')}
          description={t('notFound.description')}
          action={
            <Link className={styles.textLink} to="/shops">
              {t('notFound.action')}
            </Link>
          }
        />
      </div>
    )
  }

  const { shop, working_hours, services, offers, reviews, today, open_closes_at } = details
  const cheapest = services.length > 0 ? Math.min(...services.map((s) => s.price_poisha)) : null

  const number = new Intl.NumberFormat(locale)
  const oneDecimal = new Intl.NumberFormat(locale, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })
  const taka = new Intl.NumberFormat(locale, { maximumFractionDigits: 0 })
  const dateFormat = new Intl.DateTimeFormat(locale, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'Asia/Dhaka',
  })
  const money = (poisha: number) => taka.format(poisha / 100)

  const rating = oneDecimal.format(shop.rating_average)
  const offeredServiceIds = new Set(offers.flatMap((offer) => offer.service_ids))
  const serviceNames = new Map(services.map((service) => [service.id, service.name]))

  const discountText = (offer: ShopOffer): string => {
    if (offer.offer_type === 'percentage' && offer.discount_percent !== null) {
      return t('offers.percentage', { percent: number.format(offer.discount_percent) })
    }
    if (offer.discount_poisha !== null) {
      return t(offer.offer_type === 'combo' ? 'offers.combo' : 'offers.fixed', {
        amount: money(offer.discount_poisha),
      })
    }
    return ''
  }

  return (
    <div className={styles.container}>
      <Link className={styles.back} to="/shops">
        {'\u2190 '}
        {t('back')}
      </Link>

      <header className={shop.cover_image_url ? `${styles.header} ${styles.hero}` : styles.header}>
        {shop.cover_image_url && (
          <>
            <img className={styles.heroImage} src={shop.cover_image_url} alt="" />
            <div className={styles.heroShade} aria-hidden="true" />
          </>
        )}
        <div className={styles.titleRow}>
          <h1 className={styles.title}>{shop.name}</h1>
          <Badge variant={genderVariant(shop.gender_category)}>
            {t(`shops:gender.${shop.gender_category}`)}
          </Badge>
        </div>
        <div className={styles.chips}>
          {shop.review_count > 0 ? (
            <span className={`${styles.chip} ${styles.chipRating}`}>
              <span
                role="img"
                aria-label={t('shops:card.ratingLabel', { rating })}
              >
                <StarRating value={shop.rating_average} size={14} /> {rating}
              </span>
              <span className={styles.chipMuted}>
                ({t('shops:card.reviews', { count: shop.review_count })})
              </span>
            </span>
          ) : (
            <span className={styles.chip}>{t('shops:card.noReviews')}</span>
          )}
          <span className={styles.chip}>
            {shop.area}, {shop.city}
          </span>
          <span className={open_closes_at ? styles.chipOpen : styles.chipClosed}>
            <span className={styles.dot} aria-hidden="true" />
            {open_closes_at
              ? t('status.open', { time: formatTime(open_closes_at, locale) })
              : t('status.closed')}
          </span>
        </div>
        <p className={styles.description}>{shop.description}</p>
        <Link className={styles.bookButton} to={`/book/${shop.id}`}>
          {t('book:startCta')}
        </Link>
      </header>

      <ShopMedia shopId={shop.id} />

      <div className={styles.layout}>
        <div className={styles.column}>
          <section aria-labelledby="services-title">
            <h2 id="services-title" className={styles.sectionTitle}>
              {t('services.title')}
            </h2>
            {services.length === 0 ? (
              <p className={styles.muted}>{t('services.empty')}</p>
            ) : (
              <ul className={styles.list}>
                {services.map((service) => (
                  <li key={service.id}>
                    <Card padded interactive className={styles.cardItem}>
                      <div className={styles.serviceRow}>
                        <div className={styles.serviceMain}>
                          <span className={styles.serviceIcon}>
                            <ServiceIcon text={service.name} />
                          </span>
                          <div>
                            <h3 className={styles.itemTitle}>{service.name}</h3>
                            <span className={styles.durationChip}>
                              {t('services.duration', {
                                minutes: number.format(service.duration_minutes),
                              })}
                            </span>
                          </div>
                        </div>
                        <div className={styles.price}>
                          {t('services.price', { amount: money(service.price_poisha) })}
                          {offeredServiceIds.has(service.id) && (
                            <Badge variant="primary">{t('services.offer')}</Badge>
                          )}
                        </div>
                      </div>
                    </Card>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {offers.length > 0 && (
            <section aria-labelledby="offers-title">
              <h2 id="offers-title" className={styles.sectionTitle}>
                {t('offers.title')}
              </h2>
              <ul className={styles.list}>
                {offers.map((offer) => (
                  <li key={offer.id}>
                    <Card padded className={`${styles.cardItem} ${styles.offerCard}`}>
                      <p className={styles.discount}>{discountText(offer)}</p>
                      <h3 className={styles.itemTitle}>{offer.title}</h3>
                      <p className={styles.meta}>
                        {t('offers.until', { date: dateFormat.format(new Date(offer.ends_at)) })}
                      </p>
                      {offer.service_ids.length > 0 && (
                        <p className={styles.meta}>
                          {t('offers.appliesTo', {
                            services: offer.service_ids
                              .map((id) => serviceNames.get(id))
                              .filter(Boolean)
                              .join(', '),
                          })}
                        </p>
                      )}
                    </Card>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section aria-labelledby="reviews-title">
            <h2 id="reviews-title" className={styles.sectionTitle}>
              {t('reviews.title', { count: number.format(reviews.length) })}
            </h2>
            {reviews.length === 0 ? (
              <p className={styles.muted}>{t('reviews.empty')}</p>
            ) : (
              <ul className={styles.list}>
                {reviews.map((review) => (
                  <li key={review.id}>
                    <Card padded className={styles.cardItem}>
                      <div className={styles.reviewTop}>
                        <span className={styles.reviewer}>
                          <span className={styles.avatar} aria-hidden="true">
                            {Array.from(review.customer_name)[0]?.toUpperCase()}
                          </span>
                          <span className={styles.itemTitle}>{review.customer_name}</span>
                        </span>
                        <span
                          className={styles.rating}
                          role="img"
                          aria-label={t('shops:card.ratingLabel', {
                            rating: oneDecimal.format(review.rating),
                          })}
                        >
                          <StarRating value={review.rating} size={14} />{' '}
                          {oneDecimal.format(review.rating)}
                        </span>
                      </div>
                      <p className={styles.meta}>
                        {dateFormat.format(new Date(review.created_at))}
                      </p>
                      <p>{review.comment}</p>
                      {review.owner_reply && (
                        <div className={styles.reply}>
                          <p className={styles.replyLabel}>{t('reviews.reply')}</p>
                          <p>{review.owner_reply}</p>
                        </div>
                      )}
                    </Card>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        <aside className={styles.column} aria-label={shop.name}>
          <Card padded className={styles.cardItem}>
            <h2 className={styles.sectionTitle}>{t('info.address')}</h2>
            <p>{shop.address}</p>
            <h2 className={styles.sectionTitle}>{t('info.phone')}</h2>
            <p>
              <a className={styles.textLink} href={`tel:${shop.phone}`}>
                {shop.phone}
              </a>
            </p>
            <h2 className={styles.sectionTitle}>{t('info.payments')}</h2>
            <div className={styles.tags}>
              {shop.allowed_payment_modes.map((mode) => (
                <Badge key={mode} variant="info">
                  {t(`payment.${mode}`)}
                </Badge>
              ))}
            </div>
            {shop.requires_booking_approval && (
              <p className={styles.meta}>{t('info.approval')}</p>
            )}
          </Card>

          <Card padded className={styles.cardItem}>
            <h2 className={styles.sectionTitle}>{t('hours.title')}</h2>
            <ul className={styles.hours}>
              {working_hours.map((row) => (
                <li
                  key={row.day_of_week}
                  className={
                    row.day_of_week === today
                      ? `${styles.hoursRow} ${styles.hoursToday}`
                      : styles.hoursRow
                  }
                >
                  <span>
                    {weekdayName(row.day_of_week, locale)}
                    {row.day_of_week === today && (
                      <span className={styles.todayTag}>{t('hours.today')}</span>
                    )}
                  </span>
                  <span>
                    {row.is_closed
                      ? t('hours.closed')
                      : `${formatTime(row.opens_at, locale)} \u2013 ${formatTime(row.closes_at, locale)}`}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        </aside>
      </div>

      <div className={styles.stickyBar}>
        <span className={styles.stickyPrice}>
          {cheapest !== null && t('cta.from', { amount: money(cheapest) })}
        </span>
        <Link className={styles.bookButton} to={`/book/${shop.id}`}>
          {t('book:startCta')}
        </Link>
      </div>
    </div>
  )
}

// Remounted through its key when the shop id in the address changes, so every
// shop starts in the loading state.
export default function ShopDetailsPage() {
  const { shopId = '' } = useParams()
  return <Details key={shopId} shopId={shopId} />
}