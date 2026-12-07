import { useCallback, useEffect, useState } from 'react'
import type { AssistantGender, PartOfDay } from '../../api/assistant'

// The whole state of the chat lives here, so it can be read in one go.
// It is kept in sessionStorage so a page change or a login does not lose it.
// Part 5 added the answers of the guided search. Part 6 adds the booking step and the "booked" screen.

export type AssistantView = 'home' | 'find' | 'faq'

// The questions of the guided search, in the order they are asked.
export const FIND_STEPS = ['service', 'gender', 'place', 'budget', 'date', 'part', 'results', 'book', 'done'] as const
export type FindStep = (typeof FIND_STEPS)[number]

export type PlaceChoice = 'location' | 'area' | 'anywhere'

// What the customer has answered so far. Money is in integer poisha, `date` is a Dhaka day.
export interface FindAnswers {
  services: string[] // 1 to 3 words, sent to the server as they are
  gender?: AssistantGender | 'any' // 'any' = anyone
  place?: PlaceChoice
  area?: string // when place is 'area'
  lat?: number // when place is 'location' (rounded, see roundCoordinate)
  lng?: number
  maxTotalPoisha?: number // 0 = no limit
  date?: string // "YYYY-MM-DD", Dhaka day, today to 7 days ahead
  partOfDay?: PartOfDay
}

// The time the customer tapped on a result card. The price is asked from the server again
// on the booking step, so nothing about money is kept here.
export interface BookingChoice {
  shopId: string
  serviceIds: string[]
  startsAt: string // UTC, ends with Z
  staffId: string | null // set only when the card offered one person
}

// What the "booked" screen shows. No personal data: the receipt page has the rest.
export interface BookedInfo {
  bookingId: string
  shopName: string
  startsAt: string
  pending: boolean // true when the shop still has to accept the booking
}

export interface AssistantState {
  view: AssistantView
  step: FindStep
  answers: FindAnswers
  booking?: BookingChoice // only on the 'book' step
  booked?: BookedInfo // only on the 'done' step
}

export const STORAGE_KEY = 'assistant:v1'
export const MAX_SERVICES = 3
export const MAX_DAYS_AHEAD = 7

const INITIAL: AssistantState = { view: 'home', step: 'service', answers: { services: [] } }

// A Dhaka calendar day as "YYYY-MM-DD", `offset` days from today.
export function dhakaDay(offset = 0): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Dhaka',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date())
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? '00'
  // Noon UTC is the same calendar day everywhere, so adding days cannot cross a boundary.
  const base = new Date(`${get('year')}-${get('month')}-${get('day')}T12:00:00Z`)
  base.setUTCDate(base.getUTCDate() + offset)
  return base.toISOString().slice(0, 10)
}

// About 100 metres is plenty to rank shops, and it is less to keep in the browser.
export function roundCoordinate(value: number): number {
  return Math.round(value * 1000) / 1000
}

const VIEWS: readonly string[] = ['home', 'find', 'faq']
const GENDERS: readonly string[] = ['men', 'women', 'unisex', 'any']
const PARTS: readonly string[] = ['any', 'morning', 'afternoon', 'evening']
const PLACES: readonly string[] = ['location', 'area', 'anywhere']

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function cleanText(value: unknown, max: number): string | undefined {
  return typeof value === 'string' && value.trim() !== '' && value.length <= max ? value : undefined
}

function cleanNumber(value: unknown, min: number, max: number): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max
    ? value
    : undefined
}

function cleanBooking(value: unknown): BookingChoice | undefined {
  if (!isRecord(value)) return undefined
  const shopId = cleanText(value.shopId, 64)
  const startsAt = cleanText(value.startsAt, 40)
  const staffId = value.staffId === null ? null : cleanText(value.staffId, 64)
  const serviceIds = Array.isArray(value.serviceIds)
    ? value.serviceIds
        .map((id) => cleanText(id, 64))
        .filter((id): id is string => id !== undefined)
    : []
  if (!shopId || !startsAt || Number.isNaN(Date.parse(startsAt))) return undefined
  if (staffId === undefined || serviceIds.length < 1 || serviceIds.length > 20) return undefined
  return { shopId, serviceIds, startsAt, staffId }
}

function cleanBooked(value: unknown): BookedInfo | undefined {
  if (!isRecord(value)) return undefined
  const bookingId = cleanText(value.bookingId, 64)
  const shopName = cleanText(value.shopName, 200)
  const startsAt = cleanText(value.startsAt, 40)
  if (!bookingId || !shopName || !startsAt || typeof value.pending !== 'boolean') return undefined
  return { bookingId, shopName, startsAt, pending: value.pending }
}

// Anything in sessionStorage may be old or edited, so every field is checked.
function load(): AssistantState {
  try {
    const saved: unknown = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null')
    if (!isRecord(saved) || typeof saved.view !== 'string' || !VIEWS.includes(saved.view)) return INITIAL
    const raw = isRecord(saved.answers) ? saved.answers : {}

    const services = Array.isArray(raw.services)
      ? raw.services
          .map((word) => cleanText(word, 60))
          .filter((word): word is string => word !== undefined)
          .slice(0, MAX_SERVICES)
      : []
    const answers: FindAnswers = { services }
    if (typeof raw.gender === 'string' && GENDERS.includes(raw.gender)) {
      answers.gender = raw.gender as FindAnswers['gender']
    }
    if (typeof raw.place === 'string' && PLACES.includes(raw.place)) {
      answers.place = raw.place as PlaceChoice
    }
    answers.area = cleanText(raw.area, 40)
    answers.lat = cleanNumber(raw.lat, -90, 90)
    answers.lng = cleanNumber(raw.lng, -180, 180)
    answers.maxTotalPoisha = cleanNumber(raw.maxTotalPoisha, 0, 100_000_000)
    if (typeof raw.partOfDay === 'string' && PARTS.includes(raw.partOfDay)) {
      answers.partOfDay = raw.partOfDay as PartOfDay
    }
    // A saved day that has passed (or is too far ahead) is dropped, and the chat asks again.
    if (typeof raw.date === 'string' && raw.date >= dhakaDay(0) && raw.date <= dhakaDay(MAX_DAYS_AHEAD)) {
      answers.date = raw.date
    }

    let step: FindStep = FIND_STEPS.includes(saved.step as FindStep) ? (saved.step as FindStep) : 'service'
    // The "booked" screen has no answers behind it, so it is restored on its own.
    const booked = cleanBooked(saved.booked)
    if (step === 'done' && booked) {
      return { view: saved.view as AssistantView, step, answers: { services: [] }, booked }
    }
    if (step === 'done') step = 'results'
    const booking = cleanBooking(saved.booking)
    if (step === 'book' && !booking) step = 'results'
    // Never start on a step whose earlier answers are missing.
    if (services.length === 0) step = 'service'
    else if (step !== 'service' && answers.gender === undefined) step = 'gender'
    else if (FIND_STEPS.indexOf(step) > FIND_STEPS.indexOf('place') && answers.place === undefined) step = 'place'
    else if (FIND_STEPS.indexOf(step) > FIND_STEPS.indexOf('budget') && answers.maxTotalPoisha === undefined) step = 'budget'
    else if (FIND_STEPS.indexOf(step) > FIND_STEPS.indexOf('date') && answers.date === undefined) step = 'date'
    else if (FIND_STEPS.indexOf(step) >= FIND_STEPS.indexOf('results') && answers.partOfDay === undefined) step = 'part'

    return { view: saved.view as AssistantView, step, answers, booking: step === 'book' ? booking : undefined }
  } catch {
    // storage blocked or not valid JSON: start fresh
  }
  return INITIAL
}

export function useAssistant() {
  const [state, setState] = useState<AssistantState>(load)

  useEffect(() => {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state))
    } catch {
      // storage can be blocked; the chat still works for this visit
    }
  }, [state])

  // Opening a path keeps the answers, so the customer can carry on where they stopped.
  const go = useCallback((view: AssistantView) => setState((s) => ({ ...s, view })), [])
  const restart = useCallback(() => setState(INITIAL), [])

  // Saves some answers and moves to `next`. Answers that no longer fit are cleared by the caller.
  const answer = useCallback(
    (patch: Partial<FindAnswers>, next: FindStep) =>
      setState((s) => ({ ...s, step: next, booking: undefined, answers: { ...s.answers, ...patch } })),
    [],
  )
  // Goes back to an earlier question (the answers stay, so the buttons show them).
  const jump = useCallback((step: FindStep) => setState((s) => ({ ...s, step, booking: undefined })), [])
  // The customer tapped a free time on a result card: show the summary.
  const pickTime = useCallback(
    (booking: BookingChoice) => setState((s) => ({ ...s, step: 'book', booking })),
    [],
  )
  // A booking was made: the saved conversation is cleared, only the "booked" screen is kept.
  const finish = useCallback(
    (booked: BookedInfo) => setState({ view: 'find', step: 'done', answers: { services: [] }, booked }),
    [],
  )
  const back = useCallback(
    () =>
      setState((s) => {
        const index = FIND_STEPS.indexOf(s.step)
        return index === 0 ? { ...s, view: 'home' } : { ...s, step: FIND_STEPS[index - 1], booking: undefined }
      }),
    [],
  )

  return { state, go, restart, answer, jump, back, pickTime, finish }
}
