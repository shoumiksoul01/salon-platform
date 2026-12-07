import { useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { getSuggestions } from '../../api/assistant'
import type { AssistantGender, PartOfDay, SuggestionParams, Suggestions } from '../../api/assistant'
import { searchShops } from '../../api/shops'
import { useBookingFormat } from '../../hooks/useBookingFormat'
import { Button, Input } from '../ui'
import ServiceIcon from '../ServiceIcon'
import BookStep, { DoneStep } from './BookStep'
import MessageBubble, { TypingDots } from './MessageBubble'
import { scrollToAnchor } from './scroll'
import SuggestionCard from './SuggestionCard'
import { FIND_STEPS, MAX_DAYS_AHEAD, MAX_SERVICES, dhakaDay, roundCoordinate } from './useAssistant'
import type { FindAnswers, FindStep, useAssistant } from './useAssistant'
import styles from './FindFlow.module.css'

// The guided search: five questions (service, for whom, where, budget, when), then the best
// three shops. All answers are buttons or a small input. The server does the ranking.

type Assistant = ReturnType<typeof useAssistant>

interface FindFlowProps {
  state: Assistant['state']
  answer: Assistant['answer']
  jump: Assistant['jump']
  back: Assistant['back']
  pickTime: Assistant['pickTime']
  finish: Assistant['finish']
  restart: () => void // book another: the questions start again
  onAsk: () => void // opens the question path
  onNavigate: () => void // closes the chat (used by the links)
}

// The chips for the common services. `word` is what is sent to the server (its synonym table
// knows Bengali as well); the label comes from the translations.
const SERVICE_CHIPS = [
  { id: 'haircut', word: 'haircut' },
  { id: 'beard', word: 'beard' },
  { id: 'shave', word: 'shave' },
  { id: 'facial', word: 'facial' },
  { id: 'colour', word: 'hair colour' },
  { id: 'manicure', word: 'manicure' },
  { id: 'pedicure', word: 'pedicure' },
  { id: 'spa', word: 'hair spa' },
] as const

const BUDGETS_TAKA = [500, 1000, 2000, 3000] as const
const PARTS: PartOfDay[] = ['morning', 'afternoon', 'evening', 'any']
const GENDERS: (AssistantGender | 'any')[] = ['men', 'women', 'any']
const FALLBACK_AREAS = ['Mirpur', 'Dhanmondi', 'Gulshan', 'Banani']
const MAX_AREAS = 8

// The areas of the listed shops, asked once and only when the customer reaches that question.
let areasCache: string[] | null = null
async function loadAreas(): Promise<string[]> {
  if (areasCache) return areasCache
  try {
    const shops = await searchShops({
      q: '',
      gender: '',
      minRating: 0,
      maxDistanceKm: 0,
      maxFromPricePoisha: 0,
      hasOffer: false,
      openNow: false,
      sort: 'distance',
    })
    const areas = [...new Set(shops.map((shop) => shop.area.trim()).filter(Boolean))].sort().slice(0, MAX_AREAS)
    if (areas.length === 0) return FALLBACK_AREAS
    areasCache = areas
    return areas
  } catch {
    return FALLBACK_AREAS
  }
}

function toParams(answers: FindAnswers): SuggestionParams {
  return {
    services: answers.services,
    gender: answers.gender === 'any' ? undefined : answers.gender,
    area: answers.place === 'area' ? answers.area : undefined,
    lat: answers.place === 'location' ? answers.lat : undefined,
    lng: answers.place === 'location' ? answers.lng : undefined,
    maxTotalPoisha: answers.maxTotalPoisha || undefined,
    date: answers.date,
    partOfDay: answers.partOfDay,
    limit: 3,
  }
}

const NO_PLACE = { area: undefined, lat: undefined, lng: undefined }

// The area picked last time in this tab is shown first. Storage can be blocked: then nothing is kept.
const LAST_AREA_KEY = 'assistant:lastArea'
function readLastArea(): string | null {
  try {
    return sessionStorage.getItem(LAST_AREA_KEY)
  } catch {
    return null
  }
}
function saveLastArea(area: string) {
  try {
    sessionStorage.setItem(LAST_AREA_KEY, area)
  } catch {
    // ignore
  }
}

// Which question the customer is on, out of five ("when" is two buttons: the day, then the time).
const PROGRESS: Partial<Record<FindStep, number>> = { service: 1, gender: 2, place: 3, budget: 4, date: 5, part: 5 }
const PROGRESS_TOTAL = 5

function Progress({ current }: { current: number }) {
  const { t } = useTranslation('assistant')
  const text = t('flow.progress', { current, total: PROGRESS_TOTAL })
  return (
    <div
      className={styles.progress}
      role="progressbar"
      aria-label={text}
      aria-valuemin={1}
      aria-valuemax={PROGRESS_TOTAL}
      aria-valuenow={current}
    >
      <span className={styles.progressText}>{text}</span>
      <span className={styles.progressTrack} aria-hidden="true">
        <span className={styles.progressFill} style={{ width: `${(current / PROGRESS_TOTAL) * 100}%` }} />
      </span>
    </div>
  )
}

export default function FindFlow({ state, answer, jump, back, pickTime, finish, restart, onAsk, onNavigate }: FindFlowProps) {
  const { t } = useTranslation('assistant')
  const format = useBookingFormat()
  const { step, answers, booking, booked } = state
  const questionRef = useRef<HTMLDivElement>(null)

  // Each new question gets the focus (the buttons of the last one are gone) and scrolls into view.
  useEffect(() => {
    questionRef.current?.focus({ preventScroll: true })
    questionRef.current?.scrollIntoView?.({ block: 'nearest' })
  }, [step])

  const serviceLabel = (word: string) => {
    const chip = SERVICE_CHIPS.find((c) => c.word === word)
    return chip ? t(`flow.services.${chip.id}`) : word
  }
  const dayLabel = (day: string) => {
    if (day === dhakaDay(0)) return t('flow.today')
    if (day === dhakaDay(1)) return t('flow.tomorrow')
    return format.day(day)
  }
  const budgetLabel = (poisha: number) =>
    poisha === 0 ? t('flow.budgets.none') : t('flow.budgets.under', { amount: format.money(poisha) })

  // What the customer answered, as the text of their reply.
  function describe(question: FindStep): string {
    switch (question) {
      case 'service':
        return answers.services.map(serviceLabel).join(', ')
      case 'gender':
        return answers.gender ? t(`flow.genders.${answers.gender}`) : ''
      case 'place':
        if (answers.place === 'location') return t('flow.places.location')
        if (answers.place === 'area') return answers.area ?? ''
        return t('flow.places.anywhere')
      case 'budget':
        return budgetLabel(answers.maxTotalPoisha ?? 0)
      case 'date':
        return answers.date ? dayLabel(answers.date) : ''
      case 'part':
        return answers.partOfDay ? t(`flow.parts.${answers.partOfDay}`) : ''
      default:
        return ''
    }
  }

  // After a booking only the "booked" screen is shown, nothing of the old conversation.
  if (step === 'done' && booked) {
    return <DoneStep booked={booked} onRestart={restart} onAsk={onAsk} onNavigate={onNavigate} />
  }

  const earlier = FIND_STEPS.slice(0, FIND_STEPS.indexOf(step)).filter((s) => s !== 'results')

  let controls: ReactNode
  switch (step) {
    case 'service':
      controls = (
        <ServiceStep
          key={answers.services.join('|')}
          initial={answers.services}
          label={serviceLabel}
          onDone={(services) => answer({ services }, 'gender')}
        />
      )
      break
    case 'gender':
      controls = (
        <div className={styles.chips}>
          {GENDERS.map((gender) => (
            <button
              key={gender}
              type="button"
              className={styles.chip}
              aria-pressed={answers.gender === gender}
              onClick={() => answer({ gender }, 'place')}
            >
              {t(`flow.genders.${gender}`)}
            </button>
          ))}
        </div>
      )
      break
    case 'place':
      controls = <PlaceStep selected={answers} answer={answer} />
      break
    case 'budget':
      controls = (
        <BudgetStep
          selected={answers.maxTotalPoisha}
          label={budgetLabel}
          onPick={(poisha) => answer({ maxTotalPoisha: poisha }, 'date')}
        />
      )
      break
    case 'date':
      controls = (
        <div className={styles.chips}>
          {Array.from({ length: MAX_DAYS_AHEAD + 1 }, (_, offset) => dhakaDay(offset)).map((day) => (
            <button
              key={day}
              type="button"
              className={styles.chip}
              aria-pressed={answers.date === day}
              onClick={() => answer({ date: day }, 'part')}
            >
              {dayLabel(day)}
            </button>
          ))}
        </div>
      )
      break
    case 'part':
      controls = (
        <div className={styles.chips}>
          {PARTS.map((part) => (
            <button
              key={part}
              type="button"
              className={styles.chip}
              aria-pressed={answers.partOfDay === part}
              onClick={() => answer({ partOfDay: part }, 'results')}
            >
              {t(`flow.parts.${part}`)}
            </button>
          ))}
        </div>
      )
      break
    case 'results':
      controls = <ResultsStep answers={answers} answer={answer} jump={jump} pickTime={pickTime} onNavigate={onNavigate} />
      break
    case 'book':
      controls = booking ? (
        <BookStep
          key={`${booking.shopId}|${booking.startsAt}`}
          booking={booking}
          jump={jump}
          finish={finish}
          onNavigate={onNavigate}
        />
      ) : null
      break
  }

  const progress = PROGRESS[step]

  return (
    <>
      {progress !== undefined && <Progress current={progress} />}

      {earlier.map((question) => (
        <div key={question} className={styles.exchange}>
          <MessageBubble>{t(`flow.q.${question}`)}</MessageBubble>
          <MessageBubble from="user">{describe(question)}</MessageBubble>
        </div>
      ))}

      <div ref={questionRef} tabIndex={-1} className={styles.question}>
        <MessageBubble>{t(`flow.q.${step}`)}</MessageBubble>
      </div>

      {controls}

      <div className={styles.backBar}>
        <Button variant="ghost" onClick={back}>
          {t('flow.back')}
        </Button>
      </div>
    </>
  )
}

// ---------------------------------------------------------------------------------------------
// Question 1: what service (up to three, from the chips or typed)

interface ServiceStepProps {
  initial: string[]
  label: (word: string) => string
  onDone: (services: string[]) => void
}

function ServiceStep({ initial, label, onDone }: ServiceStepProps) {
  const { t } = useTranslation('assistant')
  const [picked, setPicked] = useState<string[]>(initial)
  const [typed, setTyped] = useState('')

  const chipWords: string[] = SERVICE_CHIPS.map((chip) => chip.word)
  const words = [...chipWords, ...picked.filter((word) => !chipWords.includes(word))]
  const full = picked.length >= MAX_SERVICES

  function toggle(word: string) {
    setPicked((current) =>
      current.includes(word)
        ? current.filter((w) => w !== word)
        : current.length >= MAX_SERVICES
          ? current
          : [...current, word],
    )
  }

  function addTyped(event: FormEvent) {
    event.preventDefault()
    const word = typed.trim().slice(0, 60)
    if (!word || full) return
    if (!picked.some((p) => p.toLowerCase() === word.toLowerCase())) setPicked([...picked, word])
    setTyped('')
  }

  return (
    <div className={styles.step}>
      <p className={styles.hint}>{t('flow.serviceHint', { max: MAX_SERVICES })}</p>
      <div className={styles.chips}>
        {words.map((word) => {
          const on = picked.includes(word)
          return (
            <button
              key={word}
              type="button"
              className={styles.chip}
              aria-pressed={on}
              disabled={!on && full}
              onClick={() => toggle(word)}
            >
              <ServiceIcon text={word} size={18} />
              {label(word)}
            </button>
          )
        })}
      </div>
      <form className={styles.inline} onSubmit={addTyped}>
        <Input
          value={typed}
          maxLength={60}
          disabled={full}
          onChange={(event) => setTyped(event.target.value)}
          aria-label={t('flow.typeService')}
          placeholder={t('flow.typeService')}
        />
        <Button type="submit" variant="secondary" disabled={full || typed.trim() === ''}>
          {t('flow.add')}
        </Button>
      </form>
      <Button disabled={picked.length === 0} onClick={() => onDone(picked)}>
        {t('flow.next')}
      </Button>
    </div>
  )
}

// ---------------------------------------------------------------------------------------------
// Question 3: where (my location, an area, or anywhere)

interface PlaceStepProps {
  selected: FindAnswers
  answer: Assistant['answer']
}

function PlaceStep({ selected, answer }: PlaceStepProps) {
  const { t } = useTranslation('assistant')
  const [areas, setAreas] = useState<string[]>(FALLBACK_AREAS)
  const [location, setLocation] = useState<'idle' | 'asking' | 'failed'>('idle')
  const [lastArea] = useState(readLastArea)

  useEffect(() => {
    let cancelled = false
    void loadAreas().then((list) => {
      if (!cancelled) setAreas(list)
    })
    return () => {
      cancelled = true
    }
  }, [])

  // Only asked after the customer taps the button, never on its own.
  function askLocation() {
    if (!('geolocation' in navigator)) {
      setLocation('failed')
      return
    }
    setLocation('asking')
    navigator.geolocation.getCurrentPosition(
      (position) =>
        answer(
          {
            place: 'location',
            area: undefined,
            lat: roundCoordinate(position.coords.latitude),
            lng: roundCoordinate(position.coords.longitude),
          },
          'budget',
        ),
      () => setLocation('failed'),
      { timeout: 10_000, maximumAge: 300_000 },
    )
  }

  return (
    <div className={styles.step}>
      <Button variant="secondary" loading={location === 'asking'} onClick={askLocation}>
        {t('flow.places.location')}
      </Button>
      {location === 'failed' && (
        <p className={styles.note} role="status">
          {t('flow.locationFailed')}
        </p>
      )}
      <div className={styles.chips}>
        {(lastArea && areas.includes(lastArea) ? [lastArea, ...areas.filter((a) => a !== lastArea)] : areas).map((area) => (
          <button
            key={area}
            type="button"
            className={styles.chip}
            aria-pressed={selected.place === 'area' && selected.area === area}
            onClick={() => {
              saveLastArea(area)
              answer({ place: 'area', area, lat: undefined, lng: undefined }, 'budget')
            }}
          >
            {area}
          </button>
        ))}
        <button
          type="button"
          className={styles.chip}
          aria-pressed={selected.place === 'anywhere'}
          onClick={() => answer({ place: 'anywhere', ...NO_PLACE }, 'budget')}
        >
          {t('flow.places.anywhere')}
        </button>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------------------------
// Question 4: budget for the whole visit, in taka

interface BudgetStepProps {
  selected: number | undefined
  label: (poisha: number) => string
  onPick: (poisha: number) => void
}

const MAX_BUDGET_TAKA = 100_000

function BudgetStep({ selected, label, onPick }: BudgetStepProps) {
  const { t } = useTranslation('assistant')
  const [typed, setTyped] = useState('')
  const taka = Number(typed)
  const typedOk = typed.trim() !== '' && Number.isInteger(taka) && taka >= 1 && taka <= MAX_BUDGET_TAKA

  function submit(event: FormEvent) {
    event.preventDefault()
    if (typedOk) onPick(taka * 100)
  }

  return (
    <div className={styles.step}>
      <div className={styles.chips}>
        {[...BUDGETS_TAKA.map((amount) => amount * 100), 0].map((poisha) => (
          <button
            key={poisha}
            type="button"
            className={styles.chip}
            aria-pressed={selected === poisha}
            onClick={() => onPick(poisha)}
          >
            {label(poisha)}
          </button>
        ))}
      </div>
      <form className={styles.inline} onSubmit={submit}>
        <Input
          type="number"
          inputMode="numeric"
          min={1}
          max={MAX_BUDGET_TAKA}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          aria-label={t('flow.typeBudget')}
          placeholder={t('flow.typeBudget')}
        />
        <Button type="submit" variant="secondary" disabled={!typedOk}>
          {t('flow.set')}
        </Button>
      </form>
    </div>
  )
}

// ---------------------------------------------------------------------------------------------
// The answer: up to three shops, or the reason there are none and what to change

interface ResultsStepProps {
  answers: FindAnswers
  answer: Assistant['answer']
  jump: Assistant['jump']
  pickTime: Assistant['pickTime']
  onNavigate: () => void
}

interface Outcome {
  request: object
  data: Suggestions | null // null = the call failed
}

function ResultsStep({ answers, answer, jump, pickTime, onNavigate }: ResultsStepProps) {
  const { t } = useTranslation('assistant')
  const [attempt, setAttempt] = useState(0)
  const [outcome, setOutcome] = useState<Outcome | null>(null)
  const [slowFor, setSlowFor] = useState<object | null>(null)
  const anchorRef = useRef<HTMLDivElement>(null)

  // One object per question to the server, so a late answer to an old question is ignored.
  const request = useMemo(() => ({ params: toParams(answers), attempt }), [answers, attempt])

  useEffect(() => {
    let cancelled = false
    // The free server can need a minute to wake up: say so after a few seconds.
    const timer = setTimeout(() => {
      if (!cancelled) setSlowFor(request)
    }, 6000)
    getSuggestions(request.params)
      .then((data) => {
        if (!cancelled) setOutcome({ request, data })
      })
      .catch(() => {
        if (!cancelled) setOutcome({ request, data: null })
      })
      .finally(() => clearTimeout(timer))
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [request])

  // The answer appears below the question: scroll so its first message is in view.
  const answered = outcome !== null && outcome.request === request && outcome.data !== null
  useEffect(() => {
    if (answered) scrollToAnchor(anchorRef.current)
  }, [answered, request])

  const day = answers.date ?? dhakaDay(0)

  if (outcome === null || outcome.request !== request) {
    return (
      <>
        <MessageBubble>
          {t('flow.loading')} <TypingDots />
        </MessageBubble>
        {slowFor === request && <MessageBubble>{t('flow.waking')}</MessageBubble>}
      </>
    )
  }

  if (outcome.data === null) {
    return (
      <>
        <MessageBubble>{t('flow.error')}</MessageBubble>
        <div>
          <Button variant="secondary" onClick={() => setAttempt((n) => n + 1)}>
            {t('flow.retry')}
          </Button>
        </div>
      </>
    )
  }

  const { items, reason } = outcome.data

  if (items.length > 0) {
    return (
      <>
        <div ref={anchorRef} className={styles.anchor} aria-hidden="true" />
        <MessageBubble>{t('flow.resultsIntro', { shops: items.length })}</MessageBubble>
        {items.map((item) => (
          <SuggestionCard
            key={item.shop.id}
            item={item}
            day={day}
            showDistance={answers.place === 'location'}
            onNavigate={onNavigate}
            onPickTime={(startsAt, staffIds) =>
              pickTime({
                shopId: item.shop.id,
                serviceIds: item.services.map((service) => service.id),
                startsAt,
                // One person offered: book that person. Several: anyone who is free.
                staffId: staffIds.length === 1 ? staffIds[0] : null,
              })
            }
          />
        ))}
        <div className={styles.chips}>
          <Button variant="secondary" onClick={() => jump('date')}>
            {t('flow.fix.anotherDay')}
          </Button>
          <Button variant="secondary" onClick={() => jump('budget')}>
            {t('flow.fix.changeBudget')}
          </Button>
        </div>
      </>
    )
  }

  // Nothing found: say why, and offer the change that is most likely to help.
  const why = reason ?? 'no_service_match'
  return (
    <>
      <div ref={anchorRef} className={styles.anchor} aria-hidden="true" />
      <MessageBubble>{t(`flow.reasons.${why}`)}</MessageBubble>
      <div className={styles.chips}>
        {why === 'no_service_match' && (
          <Button variant="secondary" onClick={() => jump('service')}>
            {t('flow.fix.changeService')}
          </Button>
        )}
        {why === 'no_shop_in_area' && (
          <>
            <Button variant="secondary" onClick={() => jump('place')}>
              {t('flow.fix.anotherArea')}
            </Button>
            <Button variant="secondary" onClick={() => answer({ place: 'anywhere', ...NO_PLACE }, 'results')}>
              {t('flow.places.anywhere')}
            </Button>
          </>
        )}
        {why === 'over_budget' && (
          <>
            <Button variant="secondary" onClick={() => jump('budget')}>
              {t('flow.fix.changeBudget')}
            </Button>
            <Button variant="secondary" onClick={() => answer({ maxTotalPoisha: 0 }, 'results')}>
              {t('flow.budgets.none')}
            </Button>
          </>
        )}
        {why === 'no_free_slot' && (
          <>
            <Button variant="secondary" onClick={() => jump('date')}>
              {t('flow.fix.anotherDay')}
            </Button>
            {answers.partOfDay !== 'any' && (
              <Button variant="secondary" onClick={() => answer({ partOfDay: 'any' }, 'results')}>
                {t('flow.parts.any')}
              </Button>
            )}
          </>
        )}
      </div>
    </>
  )
}
