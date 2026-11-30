import { getShopDetails } from './shops'
import type { ShopOffer } from './shops'
import { freeSlotsForNewBooking } from './bookings'
import { ApiError, apiConfigured, apiFetch, apiFetchAll } from './http'
import { getMockMode, mockDelay } from './mock'
import {
  services as allServices,
  shops as allShops,
  type PaymentMode,
  type Service,
  type Shop,
} from '../mocks/shops'
import { staffMembers, staffServices } from '../mocks/bookings'

// Mock data until VITE_API_URL points at the backend. BOOK-01 (options and offers), BOOK-02 (slots)
// and BOOK-03 (the priced review) all use the real API when it is set.
const USE_MOCK = !apiConfigured

const DAY_MS = 24 * 60 * 60 * 1000
const DHAKA_OFFSET_MS = 6 * 60 * 60 * 1000
const BOOKING_DAYS = 14

export interface BookableStaff {
  id: string
  full_name: string
  role_title: string
  service_ids: string[] // the services this person does
}

// Everything BOOK-01 needs, in one call. null means the shop was not found or is not approved.
export interface BookingOptions {
  shop: Pick<Shop, 'id' | 'name'>
  services: Service[]
  offers: ShopOffer[]
  staff: BookableStaff[]
}

function staffForShop(shopId: string): BookableStaff[] {
  return staffMembers
    .filter((member) => member.shop_id === shopId && member.is_active)
    .map((member) => ({
      id: member.id,
      full_name: member.full_name,
      role_title: member.role_title,
      service_ids: staffServices
        .filter((link) => link.staff_id === member.id)
        .map((link) => link.service_id),
    }))
}

export async function getBookingOptions(shopId: string): Promise<BookingOptions | null> {
  if (USE_MOCK) {
    const details = await getShopDetails(shopId)
    if (!details) return null
    return {
      shop: details.shop,
      services: details.services.filter((service) => service.is_active),
      offers: details.offers,
      staff: staffForShop(shopId),
    }
  }

  try {
    const [shop, services, staff, offers] = await Promise.all([
      apiFetch<Pick<Shop, 'id' | 'name'>>(`/shops/${shopId}`),
      apiFetchAll<Service>(`/shops/${shopId}/services`),
      apiFetchAll<BookableStaff>(`/shops/${shopId}/staff`),
      apiFetchAll<ShopOffer>(`/shops/${shopId}/offers`),
    ])
    return { shop, services, offers, staff }
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

// One free start time, with every staff member who is free then (BOOK-02).
export interface Slot {
  starts_at: string // ISO UTC
  staff_ids: string[]
}

export interface SlotDay {
  date: string // YYYY-MM-DD in Dhaka
  slots: Slot[] // empty when the day is closed or full
}

// A staff member who can take this booking. Used to show a name for each staff id in a slot.
export interface SlotStaff {
  id: string
  full_name: string
}

export interface SlotOptions {
  shop_name: string
  services: Pick<Service, 'id' | 'name' | 'price_poisha' | 'duration_minutes'>[]
  total_minutes: number
  total_poisha: number
  staff_name: string | null // set when one staff member was chosen in BOOK-01
  staff: SlotStaff[] // everyone who could take this booking (one person when staff_name is set)
  days: SlotDay[]
}

// Free times for the next two weeks. staffId null = anyone who does all the chosen services.
export async function getSlotOptions(
  shopId: string,
  serviceIds: string[],
  staffId: string | null,
): Promise<SlotOptions> {
  if (!USE_MOCK) {
    const query = new URLSearchParams({ days: String(BOOKING_DAYS) })
    for (const id of serviceIds) query.append('service_ids', id)
    if (staffId) query.set('staff_id', staffId)
    return apiFetch<SlotOptions>(`/shops/${shopId}/slots?${query.toString()}`)
  }

  return mockDelay(() => {
    if (getMockMode() === 'error') throw new Error('mock error')

    const chosen = allServices.filter(
      (service) => service.shop_id === shopId && serviceIds.includes(service.id),
    )
    const totalMinutes = chosen.reduce((sum, service) => sum + service.duration_minutes, 0)
    const totalPoisha = chosen.reduce((sum, service) => sum + service.price_poisha, 0)

    const capable = staffForShop(shopId).filter((member) =>
      serviceIds.every((id) => member.service_ids.includes(id)),
    )
    const candidates = staffId ? capable.filter((member) => member.id === staffId) : capable

    const days: SlotDay[] = []
    for (let i = 0; i < BOOKING_DAYS; i += 1) {
      const date = new Date(Date.now() + DHAKA_OFFSET_MS + i * DAY_MS).toISOString().slice(0, 10)
      const byStart = new Map<string, string[]>()
      if (getMockMode() !== 'empty' && chosen.length > 0) {
        for (const member of candidates) {
          for (const start of freeSlotsForNewBooking(shopId, member.id, totalMinutes, date)) {
            byStart.set(start, [...(byStart.get(start) ?? []), member.id])
          }
        }
      }
      const slots = [...byStart.entries()]
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([starts_at, staff_ids]) => ({ starts_at, staff_ids }))
      days.push({ date, slots })
    }

    return {
      shop_name: allShops.find((shop) => shop.id === shopId)?.name ?? '',
      services: chosen.map(({ id, name, price_poisha, duration_minutes }) => ({
        id,
        name,
        price_poisha,
        duration_minutes,
      })),
      total_minutes: totalMinutes,
      total_poisha: totalPoisha,
      staff_name: candidates.length === 1 && staffId ? candidates[0].full_name : null,
      staff: candidates.map(({ id, full_name }) => ({ id, full_name })),
      days,
    }
  })
}

// The offer applied to a booking, as a discount in poisha (BOOK-03).
export interface AppliedOffer {
  id: string
  title: string
  discount_poisha: number
}

// Everything BOOK-03 needs to show the booking before payment.
export interface ReviewOptions {
  shop_id: string
  shop_name: string
  shop_address: string
  requires_booking_approval: boolean
  allowed_payment_modes: PaymentMode[]
  services: Pick<Service, 'id' | 'name' | 'price_poisha' | 'duration_minutes'>[]
  staff_name: string | null // the person assigned in BOOK-02
  starts_at: string // ISO UTC
  total_minutes: number
  subtotal_poisha: number
  offer: AppliedOffer | null
  total_poisha: number
}

// One offer per booking: the active, in-date offer that gives the biggest discount.
// A combo offer needs all of its services in the booking. The discount never goes above
// the price of the services the offer covers.
function bestOffer(
  offers: ShopOffer[],
  chosen: Pick<Service, 'id' | 'price_poisha'>[],
  nowMs: number,
): AppliedOffer | null {
  const chosenIds = new Set(chosen.map((service) => service.id))
  let best: AppliedOffer | null = null

  for (const offer of offers) {
    if (!offer.is_active) continue
    if (nowMs < Date.parse(offer.starts_at) || nowMs > Date.parse(offer.ends_at)) continue

    const covered = chosen.filter((service) => offer.service_ids.includes(service.id))
    if (covered.length === 0) continue
    if (offer.offer_type === 'combo' && !offer.service_ids.every((id) => chosenIds.has(id))) continue

    const coveredPoisha = covered.reduce((sum, service) => sum + service.price_poisha, 0)
    let discount = 0
    if (offer.discount_percent !== null) {
      discount = Math.round((coveredPoisha * offer.discount_percent) / 100)
    } else if (offer.discount_poisha !== null) {
      discount = offer.discount_poisha
    }
    discount = Math.min(discount, coveredPoisha)

    if (discount > 0 && (!best || discount > best.discount_poisha)) {
      best = { id: offer.id, title: offer.title, discount_poisha: discount }
    }
  }
  return best
}

// The booking in progress, priced and ready to review. null means the shop was not found
// or is not approved.
export async function getReviewOptions(
  shopId: string,
  serviceIds: string[],
  startsAt: string,
  assignedStaffId: string | null,
): Promise<ReviewOptions | null> {
  if (!USE_MOCK) {
    // The server prices the booking (services minus the best offer), so the total here is the
    // same one the booking will be charged.
    const query = new URLSearchParams({ starts_at: startsAt })
    for (const id of serviceIds) query.append('service_ids', id)
    if (assignedStaffId) query.set('staff_id', assignedStaffId)
    try {
      return await apiFetch<ReviewOptions>(`/shops/${shopId}/review?${query.toString()}`)
    } catch (error) {
      if (error instanceof ApiError && error.status === 404 && error.code === 'shop_not_found') {
        return null
      }
      throw error
    }
  }

  const details = await getShopDetails(shopId)
  if (!details) return null

  const chosen = details.services.filter(
    (service) => service.is_active && serviceIds.includes(service.id),
  )
  const totalMinutes = chosen.reduce((sum, service) => sum + service.duration_minutes, 0)
  const subtotal = chosen.reduce((sum, service) => sum + service.price_poisha, 0)
  const offer = bestOffer(details.offers, chosen, Date.now())
  const staff = staffForShop(shopId).find((member) => member.id === assignedStaffId)

  return {
    shop_id: details.shop.id,
    shop_name: details.shop.name,
    shop_address: details.shop.address,
    requires_booking_approval: details.shop.requires_booking_approval,
    allowed_payment_modes: details.shop.allowed_payment_modes,
    services: chosen.map(({ id, name, price_poisha, duration_minutes }) => ({
      id,
      name,
      price_poisha,
      duration_minutes,
    })),
    staff_name: staff?.full_name ?? null,
    starts_at: startsAt,
    total_minutes: totalMinutes,
    subtotal_poisha: subtotal,
    offer,
    total_poisha: subtotal - (offer?.discount_poisha ?? 0),
  }
}