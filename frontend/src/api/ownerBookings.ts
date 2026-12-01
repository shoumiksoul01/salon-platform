import { DEMO_SHOP_ID, bookingItems, bookings, staffMembers } from '../mocks/bookings'
import type { Booking, BookingStatus, CancelledBy, PaymentMethod, PaymentStatus } from '../mocks/bookings'
import { apiConfigured, apiFetch, apiFetchAll } from './http'
import { getMockMode, mockDelay } from './mock'

// Mock data until VITE_API_URL is set (see http.ts). Real mode: listOwnerBookings (FR-04.1) and
// applyBookingAction (FR-04.2 accept and reject, FR-04.4 arrive, start, complete, no-show, cancel).
// Pages call the functions below and never import the fixtures.
const USE_MOCK = !apiConfigured

export type { BookingStatus, CancelledBy, PaymentMethod, PaymentStatus }

// What the owner can do to a booking (FR-04.2, FR-04.4, FR-05.4).
//   accept, reject    a booking that waits for the owner's answer
//   arrive            the customer is at the shop
//   start, complete   the service begins and ends
//   no_show           a confirmed customer who did not come (FR-05.4)
//   cancel            the shop cancels a confirmed booking
export type BookingAction = 'accept' | 'reject' | 'arrive' | 'start' | 'complete' | 'no_show' | 'cancel'

// A booking as the owner pages need it. `actions` says what is allowed right now. The server
// decides it (the mock works it out here), so the page never has to know the rules.
export interface OwnerBooking {
  id: string
  customer_name: string
  /** Earlier no-shows of this customer, for the warning in FR-05.4. */
  customer_no_shows: number
  staff_id: string | null
  staff_name: string | null
  service_names: string[]
  starts_at: string
  ends_at: string
  status: BookingStatus
  total_poisha: number
  paid_poisha: number
  payment_method: PaymentMethod
  payment_status: PaymentStatus
  hold_expires_at: string | null
  cancelled_by: CancelledBy | null
  cancel_reason: string | null
  confirmation_requested_at: string | null
  customer_confirmed_at: string | null
  /** The shop may ask "are you coming?" now (FR-05.1). The server decides. */
  can_request_confirmation: boolean
  actions: BookingAction[]
}

const HOUR_MS = 60 * 60 * 1000
const DAY_MS = 24 * HOUR_MS
const DHAKA_OFFSET_MS = 6 * HOUR_MS

// Changes made by the page while the app is open. Reloading the page resets them.
// The customer pages keep their own copy in api/bookings.ts, so a change made here is
// not shown there until the real API is connected.
const changed = new Map<string, Booking>()

const current = (booking: Booking): Booking => changed.get(booking.id) ?? booking

function endOfTodayMs(now: number): number {
  const local = now + DHAKA_OFFSET_MS
  return Math.floor(local / DAY_MS) * DAY_MS + DAY_MS - 1 - DHAKA_OFFSET_MS
}

function allowedActions(booking: Booking, now: number): BookingAction[] {
  switch (booking.status) {
    case 'pending':
      // A booking that waits for its online payment is not the owner's to answer yet.
      return booking.hold_expires_at ? [] : ['accept', 'reject']
    case 'confirmed': {
      const start = Date.parse(booking.starts_at)
      const actions: BookingAction[] = []
      if (start <= endOfTodayMs(now)) actions.push('arrive')
      if (now >= start) actions.push('no_show')
      actions.push('cancel')
      return actions
    }
    case 'arrived':
      return ['start']
    case 'in_service':
      return ['complete']
    default:
      return []
  }
}

// FR-05.1: the shop may ask once, in the last 24 hours before the start.
function canRequestConfirmation(booking: Booking, now: number): boolean {
  const start = Date.parse(booking.starts_at)
  return (
    booking.status === 'confirmed' &&
    booking.confirmation_requested_at === null &&
    booking.customer_confirmed_at === null &&
    start > now &&
    start <= now + DAY_MS
  )
}

function toOwnerBooking(booking: Booking): OwnerBooking {
  return {
    id: booking.id,
    customer_name: booking.customer_name,
    customer_no_shows: bookings
      .map(current)
      .filter(
        (other) =>
          other.id !== booking.id && other.customer_id === booking.customer_id && other.status === 'no_show',
      ).length,
    staff_id: booking.staff_id,
    staff_name: staffMembers.find((member) => member.id === booking.staff_id)?.full_name ?? null,
    service_names: bookingItems.filter((item) => item.booking_id === booking.id).map((item) => item.service_name),
    starts_at: booking.starts_at,
    ends_at: booking.ends_at,
    status: booking.status,
    total_poisha: booking.total_poisha,
    paid_poisha: booking.paid_poisha,
    payment_method: booking.payment_method,
    payment_status: booking.payment_status,
    hold_expires_at: booking.hold_expires_at,
    cancelled_by: booking.cancelled_by,
    cancel_reason: booking.cancel_reason,
    confirmation_requested_at: booking.confirmation_requested_at,
    customer_confirmed_at: booking.customer_confirmed_at,
    can_request_confirmation: canRequestConfirmation(booking, Date.now()),
    actions: allowedActions(booking, Date.now()),
  }
}

// Synchronous versions of the two functions below, for other mock modules. The live queue
// (api/ownerQueue.ts) uses them so that checking a customer in also marks the booking as arrived.
export function ownerBookingsNow(): OwnerBooking[] {
  return bookings
    .map(current)
    .filter((booking) => booking.shop_id === DEMO_SHOP_ID)
    .map(toOwnerBooking)
}

export function applyBookingActionNow(id: string, action: BookingAction, reason = ''): OwnerBooking {
  const booking = bookings.map(current).find((item) => item.id === id && item.shop_id === DEMO_SHOP_ID)
  if (!booking) throw new Error('booking_not_found')
  if (!allowedActions(booking, Date.now()).includes(action)) throw new Error('action_not_allowed')

  const next: Booking = { ...booking }
  switch (action) {
    case 'accept':
      next.status = 'confirmed'
      break
    case 'arrive':
      next.status = 'arrived'
      break
    case 'start':
      next.status = 'in_service'
      break
    case 'complete':
      next.status = 'completed'
      // Pay at the shop: the owner takes the money when the service ends.
      if (next.payment_method === 'pay_at_shop' && next.payment_status === 'pending') {
        next.payment_status = 'paid'
        next.paid_poisha = next.total_poisha
      }
      break
    case 'no_show':
      next.status = 'no_show'
      break
    case 'reject':
    case 'cancel':
      if (!reason.trim()) throw new Error('reason_required')
      next.status = 'cancelled'
      next.cancelled_by = 'shop'
      next.cancel_reason = reason.trim()
      if (next.paid_poisha > 0) next.payment_status = 'refunded'
      break
  }
  changed.set(next.id, next)
  return toOwnerBooking(next)
}

// All bookings of the owner's shop, in no particular order. The page sorts and groups them.
export async function listOwnerBookings(): Promise<OwnerBooking[]> {
  if (USE_MOCK) {
    return mockDelay(() => {
      const mode = getMockMode()
      if (mode === 'error') throw new Error('Mock error: could not load the bookings')
      if (mode === 'empty') return []
      return ownerBookingsNow()
    })
  }
  return apiFetchAll<OwnerBooking>('/shops/me/bookings')
}

// Moves a booking one step. A reason is required to reject or cancel (the customer sees it).
// When the shop cancels, the customer gets back everything they paid.
export async function applyBookingAction(
  id: string,
  action: BookingAction,
  reason = '',
): Promise<OwnerBooking> {
  if (USE_MOCK) {
    return mockDelay(() => applyBookingActionNow(id, action, reason))
  }
  if (action === 'accept') {
    return apiFetch<OwnerBooking>(`/shops/me/bookings/${id}/accept`, { method: 'POST' })
  }
  if (action === 'reject' || action === 'cancel') {
    if (!reason.trim()) throw new Error('reason_required')
    return apiFetch<OwnerBooking>(`/shops/me/bookings/${id}/${action}`, {
      method: 'POST',
      body: { reason: reason.trim() },
    })
  }
  // arrive, start, complete and no_show take no body.
  return apiFetch<OwnerBooking>(`/shops/me/bookings/${id}/${action}`, { method: 'POST' })
}



// FR-05.1: the shop asks the customer "are you coming?". Allowed once, for a confirmed booking
// that starts within 24 hours (`can_request_confirmation`).
export async function requestConfirmation(id: string): Promise<OwnerBooking> {
  if (USE_MOCK) {
    return mockDelay(() => {
      const booking = bookings.map(current).find((item) => item.id === id && item.shop_id === DEMO_SHOP_ID)
      if (!booking) throw new Error('booking_not_found')
      if (!canRequestConfirmation(booking, Date.now())) throw new Error('action_not_allowed')
      const next: Booking = { ...booking, confirmation_requested_at: new Date().toISOString() }
      changed.set(next.id, next)
      return toOwnerBooking(next)
    })
  }
  return apiFetch<OwnerBooking>(`/shops/me/bookings/${id}/request_confirmation`, { method: 'POST' })
}
