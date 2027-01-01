import { useRef, useState, type FormEvent, type PointerEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Badge, Button, Card, EmptyState, Input, ScissorsLoader, Skeleton } from '../../components/ui'
import { ASSISTANT_OPEN_EVENT, isAssistantEnabled } from '../../components/assistant/enabled'
import { saveDraft } from '../../booking/bookingDraft'
import { useAsync } from '../../hooks/useAsync'
import { useReducedMotion } from '../../hooks/useReducedMotion'
import {
  listFeaturedOffers,
  listNearbyShops,
  type FeaturedOffer,
  type NearbyShop,
} from '../../api/shops'
import StarRating from '../../components/StarRating'
import ServiceIcon from '../../components/ServiceIcon'
import { genderVariant } from './genderBadge'
import { markCoverForTransition } from './coverTransition'
import styles from './HomePage.module.css'

// Files in frontend/public/hero/ (the video is added in its own commit).
const HERO_VIDEO = '/hero/hero.mp4'
const HERO_POSTER = '/hero/hero-poster.jpg'

// Stable functions, so useAsync does not reload on every render.
const loadNearby = () => listNearbyShops(6)
// Days left are worked out here (not while rendering), so the cards stay pure.
type OfferView = FeaturedOffer & { days_left: number }
const loadOffers = (): Promise<OfferView[]> =>
  listFeaturedOffers(4).then((list) =>
    list.map((offer) => ({
      ...offer,
      days_left: Math.ceil((Date.parse(offer.ends_at) - Date.now()) / 86_400_000),
    })),
  )

// One-click searches under the search box. `q` is what the shop search looks for (service names and
// areas are stored in English); the label comes from the translations.
const QUICK_SEARCHES = [
  { id: 'haircut', q: 'haircut', icon: 'scissors' },
  { id: 'facial', q: 'facial', icon: 'face' },
  { id: 'beard', q: 'beard', icon: 'razor' },
  { id: 'manicure', q: 'manicure', icon: 'nails' },
  { id: 'mirpur', q: 'Mirpur', icon: 'pin' },
  { id: 'dhanmondi', q: 'Dhanmondi', icon: 'pin' },
  { id: 'gulshan', q: 'Gulshan', icon: 'pin' },
  { id: 'banani', q: 'Banani', icon: 'pin' },
] as const

const HOW_STEPS = ['find', 'pick', 'visit'] as const

const localeFor = (language: string) => (language.startsWith('bn') ? 'bn-BD' : 'en-GB')

function LoadingGrid({ label }: { label: string }) {
  return (
    <div className={styles.grid} aria-busy="true">
      <span className={styles.visuallyHidden} role="status">
        {label}
      </span>
      {[0, 1, 2].map((index) => (
        <Skeleton key={index} height="12rem" />
      ))}
      <div className={styles.loaderRow}>
        <ScissorsLoader />
      </div>
    </div>
  )
}

// The button leans toward the mouse. Off for touch and for reduced motion.
function magneticHandlers(off: boolean) {
  return {
    onPointerMove(event: PointerEvent<HTMLElement>) {
      if (off || event.pointerType !== 'mouse') return
      const box = event.currentTarget.getBoundingClientRect()
      const x = (event.clientX - box.left - box.width / 2) * 0.2
      const y = (event.clientY - box.top - box.height / 2) * 0.3
      event.currentTarget.style.translate = `${x}px ${y}px`
    },
    onPointerLeave(event: PointerEvent<HTMLElement>) {
      event.currentTarget.style.translate = ''
    },
  }
}

function ShopCard({ shop }: { shop: NearbyShop }) {
  const { t, i18n } = useTranslation('home')
  const magnetic = magneticHandlers(useReducedMotion())
  const locale = localeFor(i18n.language)
  const oneDecimal = new Intl.NumberFormat(locale, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })
  const rating = oneDecimal.format(shop.rating_average)

  // "8 PM" or "8:30 PM": the minutes only show when they are not zero.
  let closesText = ''
  if (shop.closes_at) {
    const [hours, minutes] = shop.closes_at.split(':').map(Number)
    closesText = new Date(2000, 0, 1, hours, minutes).toLocaleTimeString(locale, {
      hour: 'numeric',
      minute: minutes === 0 ? undefined : '2-digit',
      hour12: true,
    })
  }

  const money = new Intl.NumberFormat(i18n.language.startsWith('bn') ? 'bn-BD' : 'en-BD', {
    style: 'currency',
    currency: 'BDT',
    maximumFractionDigits: 0,
  })

  return (
    <li className={styles.item}>
      <Card interactive data-shop-card className={styles.cardBox}>
        {shop.cover_image_url ? (
          <img
            className={styles.shopCover}
            src={shop.cover_image_url}
            alt=""
            loading="lazy"
            data-shop-cover
          />
        ) : (
          // No photo: a gold block with the first letter, so every card has the same shape.
          <div className={styles.shopCoverPlaceholder} aria-hidden="true" data-shop-cover>
            {shop.name.trim().charAt(0).toUpperCase()}
          </div>
        )}
        <div className={styles.cardTop}>
          <h3 className={styles.cardTitle}>
            <Link
              className={styles.stretch}
              to={`/shops/${shop.id}`}
              viewTransition
              onClick={markCoverForTransition}
            >
              {shop.name}
            </Link>
          </h3>
          <Badge variant={genderVariant(shop.gender_category)}>
            {t(`gender.${shop.gender_category}`)}
          </Badge>
        </div>
        <p className={styles.meta}>
          {shop.area}, {shop.city}
        </p>
        <div className={styles.chips}>
          {shop.review_count > 0 ? (
            <span className={`${styles.chip} ${styles.chipRating}`}>
              <span role="img" aria-label={t('ratingLabel', { rating })}>
                <StarRating value={shop.rating_average} size={12} /> {rating}
              </span>
              <span className={styles.chipMuted}>({t('reviews', { count: shop.review_count })})</span>
            </span>
          ) : (
            <span className={styles.chip}>{t('noReviews')}</span>
          )}
          <span className={styles.chip}>
            {t('nearby.distance', { km: oneDecimal.format(shop.distance_km) })}
          </span>
        </div>
        <div className={styles.statusRow}>
          {shop.is_open_now !== undefined && (
            <span className={shop.is_open_now ? styles.open : styles.closed}>
              <span className={styles.dot} aria-hidden="true" />
              {shop.is_open_now
                ? t('card.openNow', { time: closesText })
                : t('card.closed')}
            </span>
          )}
          {typeof shop.from_price_poisha === 'number' && (
            <span className={styles.price}>
              {t('card.fromPrice', { price: money.format(shop.from_price_poisha / 100) })}
            </span>
          )}
        </div>
        <Link className={styles.bookPill} to={`/book/${shop.id}`} {...magnetic}>
          {t('card.book')}
        </Link>
      </Card>
    </li>
  )
}

function HowItWorks() {
  const { t } = useTranslation('home')
  return (
    <section className={styles.section} aria-labelledby="how-title">
      <div className={styles.container}>
        <h2 id="how-title" className={styles.sectionTitle}>
          {t('how.title')}
        </h2>
        <p className={styles.sectionSubtitle}>{t('how.subtitle')}</p>
        <ol className={styles.steps}>
          {HOW_STEPS.map((step) => (
            <li key={step} className={styles.step}>
              <h3 className={styles.stepTitle}>{t(`how.${step}.title`)}</h3>
              <p className={styles.stepBody}>{t(`how.${step}.body`)}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}

function OfferCard({ offer }: { offer: OfferView }) {
  const { t, i18n } = useTranslation('home')
  const locale = localeFor(i18n.language)

  let discount = ''
  if (offer.discount_percent !== null) {
    discount = t('featured.percentOff', { percent: offer.discount_percent })
  } else if (offer.discount_poisha !== null) {
    const taka = new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(
      offer.discount_poisha / 100,
    )
    discount = t('featured.saveAmount', { amount: `\u09F3${taka}` })
  }

  const until = new Date(offer.ends_at).toLocaleDateString(locale, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })

  // Within a week the date turns into a countdown in the warning colour.
  const urgent = offer.days_left <= 7
  let timeLeft = t('featured.validUntil', { date: until })
  if (urgent) {
    if (offer.days_left <= 1) timeLeft = t('featured.endsToday')
    else if (offer.days_left === 2) timeLeft = t('featured.endsTomorrow')
    else timeLeft = t('featured.endsInDays', { days: offer.days_left })
  }

  // Start a booking with the offer's services already ticked; the booking page applies the discount.
  function startBooking() {
    saveDraft({ shop_id: offer.shop_id, service_ids: offer.service_ids ?? [], staff_id: null })
  }

  return (
    <li className={styles.item}>
      <Card interactive padded={false} className={`${styles.cardBox} ${styles.ticket}`}>
        <div className={styles.ticketTop}>
          <p className={styles.discount}>{discount}</p>
          <h3 className={styles.offerTitle}>
            <Link
              className={styles.stretch}
              to={`/book/${offer.shop_id}`}
              onClick={startBooking}
            >
              {offer.title}
            </Link>
          </h3>
          <p className={styles.meta}>{offer.shop_name}</p>
        </div>
        <div className={styles.tear} aria-hidden="true" />
        <div className={styles.ticketBottom}>
          <span className={urgent ? styles.urgent : styles.timeLeft}>{timeLeft}</span>
          <span className={styles.bookNow} aria-hidden="true">
            {t('featured.bookNow')} <span className={styles.arrow}>→</span>
          </span>
        </div>
      </Card>
    </li>
  )
}

function NearbySection() {
  const { t } = useTranslation('home')
  const { state, retry } = useAsync(loadNearby)

  return (
    <section className={styles.section} aria-labelledby="nearby-title">
      <div className={styles.container}>
        <h2 id="nearby-title" className={styles.sectionTitle}>
          {t('nearby.title')}
        </h2>
        <p className={styles.sectionSubtitle}>{t('nearby.subtitle')}</p>
        {state.status === 'loading' && <LoadingGrid label={t('common:states.loading')} />}
        {state.status === 'error' && (
          <EmptyState illustration
            title={t('nearby.errorTitle')}
            description={t('nearby.errorDescription')}
            action={
              <Button variant="secondary" onClick={retry}>
                {t('common:actions.retry')}
              </Button>
            }
          />
        )}
        {state.status === 'ready' && state.data.length === 0 && (
          <EmptyState illustration title={t('nearby.emptyTitle')} description={t('nearby.emptyDescription')} />
        )}
        {state.status === 'ready' && state.data.length > 0 && (
          <ul className={styles.grid}>
            {state.data.map((shop) => (
              <ShopCard key={shop.id} shop={shop} />
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

function OffersSection() {
  const { t } = useTranslation('home')
  const { state, retry } = useAsync(loadOffers)

  return (
    <section className={styles.section} aria-labelledby="offers-title">
      <div className={styles.container}>
        <h2 id="offers-title" className={styles.sectionTitle}>
          {t('featured.title')}
        </h2>
        <p className={styles.sectionSubtitle}>{t('featured.subtitle')}</p>
        {state.status === 'loading' && <LoadingGrid label={t('common:states.loading')} />}
        {state.status === 'error' && (
          <EmptyState illustration
            title={t('featured.errorTitle')}
            description={t('featured.errorDescription')}
            action={
              <Button variant="secondary" onClick={retry}>
                {t('common:actions.retry')}
              </Button>
            }
          />
        )}
        {state.status === 'ready' && state.data.length === 0 && (
          <EmptyState illustration
            title={t('featured.emptyTitle')}
            description={t('featured.emptyDescription')}
          />
        )}
        {state.status === 'ready' && state.data.length > 0 && (
          <ul className={styles.grid}>
            {state.data.map((offer) => (
              <OfferCard key={offer.id} offer={offer} />
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

function Hero() {
  const { t } = useTranslation('home')
  const navigate = useNavigate()
  const reduceMotion = useReducedMotion()
  const magnetic = magneticHandlers(reduceMotion)
  const videoRef = useRef<HTMLVideoElement>(null)
  const [query, setQuery] = useState('')
  const [playing, setPlaying] = useState(true)
  const [videoFailed, setVideoFailed] = useState(false)

  const showVideo = !reduceMotion && !videoFailed

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = query.trim()
    navigate(trimmed ? `/shops?q=${encodeURIComponent(trimmed)}` : '/shops')
  }

  function togglePlayback() {
    const video = videoRef.current
    if (!video) return
    if (video.paused) {
      void video.play()
    } else {
      video.pause()
    }
  }

  return (
    <section className={styles.hero} aria-labelledby="home-title">
      {showVideo && (
        <video
          ref={videoRef}
          className={styles.video}
          src={HERO_VIDEO}
          poster={HERO_POSTER}
          autoPlay
          muted
          loop
          playsInline
          aria-hidden="true"
          tabIndex={-1}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onError={() => setVideoFailed(true)}
        />
      )}
      {reduceMotion && <img className={styles.video} src={HERO_POSTER} alt="" />}
      <div className={styles.overlay} aria-hidden="true" />

      <div className={styles.heroContent}>
        <h1 id="home-title" className={styles.title}>
          {t('hero.title')}
        </h1>
        <p className={styles.subtitle}>{t('hero.subtitle')}</p>
        <form className={styles.search} role="search" onSubmit={handleSubmit}>
          <div className={styles.searchField}>
            <Input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder={t('hero.searchPlaceholder')}
              aria-label={t('hero.searchLabel')}
            />
          </div>
          <Button
            type="submit"
            {...magnetic}
          >
            {t('hero.searchButton')}
          </Button>
        </form>
        <ul className={styles.quick} aria-label={t('hero.popular')}>
          {QUICK_SEARCHES.map((item) => (
            <li key={item.id}>
              <Link className={styles.quickLink} to={`/shops?q=${encodeURIComponent(item.q)}`}>
                <ServiceIcon kind={item.icon} size={16} />
                {t(`quick.${item.id}`)}
              </Link>
            </li>
          ))}
        </ul>
        <div className={styles.heroLinks}>
          <Link className={styles.browse} to="/shops">
            {t('hero.browseAll')}
          </Link>
          {isAssistantEnabled() && (
            <button
              type="button"
              className={styles.assistantLink}
              onClick={() => window.dispatchEvent(new Event(ASSISTANT_OPEN_EVENT))}
            >
              {t('hero.assistant')}
            </button>
          )}
        </div>
      </div>

      {showVideo && (
        <button
          type="button"
          className={styles.pause}
          onClick={togglePlayback}
          aria-label={playing ? t('heroVideo:pause') : t('heroVideo:play')}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
            {playing ? <path d="M6 4h4v16H6zM14 4h4v16h-4z" /> : <path d="M8 5v14l11-7z" />}
          </svg>
        </button>
      )}
    </section>
  )
}

export default function HomePage() {
  return (
    <>
      <Hero />
      <NearbySection />
      <HowItWorks />
      <OffersSection />
    </>
  )
}