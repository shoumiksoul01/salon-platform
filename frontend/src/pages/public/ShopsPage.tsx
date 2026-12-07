import { useCallback, useMemo, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  Badge,
  Button,
  Card,
  EmptyState,
  FormField,
  Input,
  Select,
  Skeleton,
  ScissorsLoader,
} from '../../components/ui'
import StarRating from '../../components/StarRating'
import { useAsync } from '../../hooks/useAsync'
import { searchShops, type ShopFilters, type ShopResult } from '../../api/shops'
import ShopsMap from './ShopsMap'
import { genderVariant } from './genderBadge'
import { markCoverForTransition } from './coverTransition'
import styles from './ShopsPage.module.css'

const GENDERS = ['men', 'women', 'unisex'] as const
const RATINGS = [3, 4, 4.5]
const DISTANCES = [2, 5, 10]
const PRICES_TAKA = [500, 1000, 2000, 3000]

type ResultsView = 'list' | 'map'

const localeFor = (language: string) => (language.startsWith('bn') ? 'bn-BD' : 'en-GB')

function pick(value: string | null, allowed: number[]): number {
  const number = Number(value)
  return allowed.includes(number) ? number : 0
}

// The address is the source of truth: unknown or invalid values fall back to "no filter".
function readFilters(params: URLSearchParams): ShopFilters {
  const gender = params.get('gender')
  const sort = params.get('sort')
  return {
    q: (params.get('q') ?? '').trim(),
    gender: gender === 'men' || gender === 'women' || gender === 'unisex' ? gender : '',
    minRating: pick(params.get('rating'), RATINGS),
    maxDistanceKm: pick(params.get('distance'), DISTANCES),
    maxFromPricePoisha: pick(params.get('price'), PRICES_TAKA) * 100,
    hasOffer: params.get('offers') === '1',
    openNow: params.get('open') === '1',
    sort: sort === 'rating' || sort === 'price' ? sort : 'distance',
  }
}

interface Option {
  value: string
  label: string
}

function OptionSelect({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: string
  options: Option[]
  onChange: (value: string) => void
}) {
  return (
    <FormField label={label}>
      {(control) => (
        <Select {...control} value={value} onChange={(event) => onChange(event.target.value)}>
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      )}
    </FormField>
  )
}

function SearchForm({ initial, onSearch }: { initial: string; onSearch: (q: string) => void }) {
  const { t } = useTranslation('shops')
  const [query, setQuery] = useState(initial)

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onSearch(query.trim())
  }

  return (
    <form className={styles.search} role="search" onSubmit={handleSubmit}>
      <FormField label={t('search.label')}>
        {(control) => (
          <Input
            {...control}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t('search.placeholder')}
          />
        )}
      </FormField>
      <Button type="submit">{t('search.button')}</Button>
    </form>
  )
}

// A round on/off button for a filter. Shows a check mark while it is on.
function Chip({
  pressed,
  onClick,
  rose = false,
  children,
}: {
  pressed: boolean
  onClick: () => void
  /** The soft rose colour, used for the "Women" button. */
  rose?: boolean
  children: string
}) {
  return (
    <button
      type="button"
      className={[styles.chip, rose ? styles.chipRose : '', pressed ? styles.chipOn : '']
        .filter(Boolean)
        .join(' ')}
      aria-pressed={pressed}
      onClick={onClick}
    >
      {children}
    </button>
  )
}

// A filter that is on, with a cross to take it off.
function ActiveChip({
  label,
  removeLabel,
  onRemove,
}: {
  label: string
  removeLabel: string
  onRemove: () => void
}) {
  return (
    <li className={styles.activeChip}>
      <span>{label}</span>
      <button type="button" className={styles.activeRemove} aria-label={removeLabel} onClick={onRemove}>
        <span aria-hidden="true">{'\u00D7'}</span>
      </button>
    </li>
  )
}

function ShopResultCard({ shop }: { shop: ShopResult }) {
  const { t, i18n } = useTranslation('shops')
  const locale = localeFor(i18n.language)
  const oneDecimal = new Intl.NumberFormat(locale, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })
  const taka = new Intl.NumberFormat(locale, { maximumFractionDigits: 0 })
  const rating = oneDecimal.format(shop.rating_average)

  return (
    <li className={styles.item}>
      <Card interactive data-shop-card className={styles.cardBox}>
        {shop.cover_image_url ? (
          <img
            className={styles.cover}
            src={shop.cover_image_url}
            alt=""
            loading="lazy"
            data-shop-cover
          />
        ) : (
          // No photo: a gold block with the first letter, so every card has the same shape.
          <div className={styles.coverPlaceholder} aria-hidden="true" data-shop-cover>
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
        <p className={`${styles.meta} ${styles.stats}`}>
          {shop.review_count > 0 ? (
            <span>
              <span className={styles.rating} role="img" aria-label={t('card.ratingLabel', { rating })}>
                <StarRating value={shop.rating_average} size={12} /> {rating}
              </span>{' '}
              ({t('card.reviews', { count: shop.review_count })})
            </span>
          ) : (
            <Badge variant="primary">{t('card.new')}</Badge>
          )}
          <span aria-hidden="true">{'\u00B7'}</span>
          <span>{t('card.distance', { km: oneDecimal.format(shop.distance_km) })}</span>
        </p>
        {shop.from_price_poisha !== null && (
          <p className={styles.meta}>
            {t('card.from', { amount: taka.format(shop.from_price_poisha / 100) })}
          </p>
        )}
        {(shop.is_open_now || shop.has_offer) && (
          <div className={styles.tags}>
            {shop.is_open_now && <Badge variant="success">{t('card.openNow')}</Badge>}
            {shop.has_offer && <Badge variant="primary">{t('card.offer')}</Badge>}
          </div>
        )}
      </Card>
    </li>
  )
}

// Remounted (through its key) whenever a filter in the address changes, so every
// new search starts in the loading state. Switching between list and map does
// not remount it, so the results are kept.
function Results({ filters, view }: { filters: ShopFilters; view: ResultsView }) {
  const { t } = useTranslation('shops')
  const load = useCallback(() => searchShops(filters), [filters])
  const { state, retry } = useAsync(load)

  if (state.status === 'loading') {
    return (
      <div className={styles.grid} aria-busy="true">
        <span className={styles.visuallyHidden} role="status">
          {t('common:states.loading')}
        </span>
        {[0, 1, 2, 3].map((index) => (
          <Skeleton key={index} height="15rem" />
        ))}
        <div className={styles.loaderRow}>
          <ScissorsLoader />
        </div>
      </div>
    )
  }

  if (state.status === 'error') {
    return (
      <EmptyState illustration
        title={t('results.errorTitle')}
        description={t('results.errorDescription')}
        action={
          <Button variant="secondary" onClick={retry}>
            {t('common:actions.retry')}
          </Button>
        }
      />
    )
  }

  if (state.data.length === 0) {
    return (
      <EmptyState illustration title={t('results.emptyTitle')} description={t('results.emptyDescription')} />
    )
  }

  return (
    <>
      <p className={styles.count} aria-live="polite">
        {t('results.count', { count: state.data.length })}
      </p>
      {view === 'map' ? (
        <ShopsMap shops={state.data} />
      ) : (
        <ul className={styles.grid}>
          {state.data.map((shop) => (
            <ShopResultCard key={shop.id} shop={shop} />
          ))}
        </ul>
      )}
    </>
  )
}

export default function ShopsPage() {
  const { t, i18n } = useTranslation('shops')
  const [searchParams, setSearchParams] = useSearchParams()
  const [filtersOpen, setFiltersOpen] = useState(false)

  const view: ResultsView = searchParams.get('view') === 'map' ? 'map' : 'list'

  // The address without "view": changing only the view must not reload the results.
  const filtersParams = new URLSearchParams(searchParams)
  filtersParams.delete('view')
  const filtersKey = filtersParams.toString()
  const filters = useMemo(() => readFilters(new URLSearchParams(filtersKey)), [filtersKey])

  const locale = localeFor(i18n.language)
  const number = new Intl.NumberFormat(locale)

  function update(changes: Record<string, string | null>) {
    const next = new URLSearchParams(searchParams)
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    setSearchParams(next, { replace: true })
  }

  // Clears every filter but keeps the search text and the chosen view.
  function clearFilters() {
    const next = new URLSearchParams()
    if (filters.q) next.set('q', filters.q)
    if (view === 'map') next.set('view', 'map')
    setSearchParams(next, { replace: true })
  }

  const activeCount = [
    filters.gender,
    filters.minRating,
    filters.maxDistanceKm,
    filters.maxFromPricePoisha,
    filters.hasOffer,
    filters.openNow,
  ].filter(Boolean).length

  // Filters that live behind "More filters" (the others are the buttons in the quick row).
  const moreCount = [filters.minRating, filters.maxDistanceKm, filters.maxFromPricePoisha].filter(
    Boolean,
  ).length
  const takaMax = filters.maxFromPricePoisha / 100
  const ratingOptions: Option[] = [
    { value: '', label: t('filters.rating.any') },
    ...RATINGS.map((rating) => ({
      value: String(rating),
      label: t('filters.rating.value', { rating: number.format(rating) }),
    })),
  ]
  const distanceOptions: Option[] = [
    { value: '', label: t('filters.distance.any') },
    ...DISTANCES.map((km) => ({
      value: String(km),
      label: t('filters.distance.value', { km: number.format(km) }),
    })),
  ]
  const priceOptions: Option[] = [
    { value: '', label: t('filters.price.any') },
    ...PRICES_TAKA.map((taka) => ({
      value: String(taka),
      label: t('filters.price.value', { amount: number.format(taka) }),
    })),
  ]
  const sortOptions: Option[] = [
    { value: 'distance', label: t('filters.sort.distance') },
    { value: 'rating', label: t('filters.sort.rating') },
    { value: 'price', label: t('filters.sort.price') },
  ]

  return (
    <div>
      <section className={styles.header} aria-labelledby="shops-title">
        <div className={styles.container}>
          <h1 id="shops-title" className={styles.title}>
            {t('title')}
          </h1>
          <p className={styles.subtitle}>{t('subtitle')}</p>
          <SearchForm
            key={filters.q}
            initial={filters.q}
            onSearch={(q) => update({ q: q || null })}
          />
        </div>
      </section>

      <div className={`${styles.container} ${styles.layout}`}>
        <section className={styles.results} aria-labelledby="results-title">
          <h2 id="results-title" className={styles.visuallyHidden}>
            {t('results.heading')}
          </h2>

          <div className={styles.chipRow} role="group" aria-label={t('quick.label')}>
            {GENDERS.map((gender) => (
              <Chip
                key={gender}
                pressed={filters.gender === gender}
                rose={gender === 'women'}
                onClick={() => update({ gender: filters.gender === gender ? null : gender })}
              >
                {t(`gender.${gender}`)}
              </Chip>
            ))}
            <Chip
              pressed={filters.openNow}
              onClick={() => update({ open: filters.openNow ? null : '1' })}
            >
              {t('filters.open')}
            </Chip>
            <Chip
              pressed={filters.hasOffer}
              onClick={() => update({ offers: filters.hasOffer ? null : '1' })}
            >
              {t('filters.offers')}
            </Chip>
          </div>

          <div className={styles.toolRow}>
            <div className={styles.viewToggle} role="group" aria-label={t('view.label')}>
              <Button
                variant={view === 'list' ? 'primary' : 'secondary'}
                aria-pressed={view === 'list'}
                onClick={() => update({ view: null })}
              >
                {t('view.list')}
              </Button>
              <Button
                variant={view === 'map' ? 'primary' : 'secondary'}
                aria-pressed={view === 'map'}
                onClick={() => update({ view: 'map' })}
              >
                {t('view.map')}
              </Button>
            </div>
            <div className={styles.sortField}>
              <OptionSelect
                label={t('filters.sort.label')}
                value={filters.sort}
                options={sortOptions}
                onChange={(value) => update({ sort: value === 'distance' ? null : value })}
              />
            </div>
            <Button
              variant="secondary"
              aria-expanded={filtersOpen}
              aria-controls="shop-filters"
              onClick={() => setFiltersOpen((open) => !open)}
            >
              {filtersOpen ? t('filters.hide') : t('filters.show')}
              {moreCount > 0 && (
                <>
                  {' '}
                  <Badge variant="primary">{number.format(moreCount)}</Badge>
                </>
              )}
            </Button>
          </div>

          <div
            id="shop-filters"
            className={filtersOpen ? `${styles.panel} ${styles.panelOpen}` : styles.panel}
          >
            <div className={styles.fields}>
              <OptionSelect
                label={t('filters.rating.label')}
                value={filters.minRating ? String(filters.minRating) : ''}
                options={ratingOptions}
                onChange={(value) => update({ rating: value || null })}
              />
              <OptionSelect
                label={t('filters.distance.label')}
                value={filters.maxDistanceKm ? String(filters.maxDistanceKm) : ''}
                options={distanceOptions}
                onChange={(value) => update({ distance: value || null })}
              />
              <OptionSelect
                label={t('filters.price.label')}
                value={filters.maxFromPricePoisha ? String(takaMax) : ''}
                options={priceOptions}
                onChange={(value) => update({ price: value || null })}
              />
            </div>
          </div>

          {(filters.q || moreCount > 0 || activeCount > 0) && (
            <ul className={styles.activeRow} aria-label={t('active.label')}>
              {filters.q && (
                <ActiveChip
                  label={t('active.search', { q: filters.q })}
                  removeLabel={t('active.remove', { name: filters.q })}
                  onRemove={() => update({ q: null })}
                />
              )}
              {filters.minRating > 0 && (
                <ActiveChip
                  label={t('filters.rating.value', { rating: number.format(filters.minRating) })}
                  removeLabel={t('active.remove', { name: t('filters.rating.label') })}
                  onRemove={() => update({ rating: null })}
                />
              )}
              {filters.maxDistanceKm > 0 && (
                <ActiveChip
                  label={t('filters.distance.value', { km: number.format(filters.maxDistanceKm) })}
                  removeLabel={t('active.remove', { name: t('filters.distance.label') })}
                  onRemove={() => update({ distance: null })}
                />
              )}
              {filters.maxFromPricePoisha > 0 && (
                <ActiveChip
                  label={t('filters.price.value', { amount: number.format(takaMax) })}
                  removeLabel={t('active.remove', { name: t('filters.price.label') })}
                  onRemove={() => update({ price: null })}
                />
              )}
              {activeCount > 0 && (
                <li>
                  <Button variant="ghost" onClick={clearFilters}>
                    {t('filters.clear')}
                  </Button>
                </li>
              )}
            </ul>
          )}

          <Results key={filtersKey} filters={filters} view={view} />
        </section>
      </div>
    </div>
  )
}