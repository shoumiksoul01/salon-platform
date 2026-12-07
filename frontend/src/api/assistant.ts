import { suggestFromMocks } from '../mocks/assistant'
import { ApiError, apiConfigured, apiFetch } from './http'
import { getMockMode, mockDelay } from './mock'

// true = use the fixtures in src/mocks/ (no VITE_API_URL). Components call the
// functions below and never import the fixtures.
const USE_MOCK = !apiConfigured

export type AssistantGender = 'men' | 'women' | 'unisex'
export type PartOfDay = 'any' | 'morning' | 'afternoon' | 'evening'
export type SuggestionReason = 'no_service_match' | 'no_shop_in_area' | 'over_budget' | 'no_free_slot'

// What the customer answered. Money is in integer poisha, `date` is a Dhaka day "YYYY-MM-DD".
export interface SuggestionParams {
  services: string[] // 1 to 3 words, English or Bengali
  gender?: AssistantGender
  area?: string
  lat?: number
  lng?: number
  maxTotalPoisha?: number // 0 or missing = no limit
  date?: string // today to 7 days ahead; missing = today
  partOfDay?: PartOfDay
  limit?: number // 1 to 5, default 3
}

// Shape of GET /api/v1/assistant/suggestions (docs/assistant.md). No private ids.
export interface SuggestedShop {
  id: string
  name: string
  area: string
  address: string
  distance_km: number // from central Dhaka unless lat and lng were sent
  cover_image_url: string | null
  is_open_now: boolean
  closes_at: string | null // "HH:MM" today, only while the shop is open
  gender_category: AssistantGender
  requires_booking_approval: boolean
  allowed_payment_modes: string[]
  rating_average: number
  review_count: number // show a rating only when this is above 0
}

export interface SuggestedService {
  id: string
  name: string
  price_poisha: number // list price
  duration_minutes: number
}

export interface SuggestedSlot {
  starts_at: string // UTC, ends with Z
  staff_ids: string[] // who is free then
}

export interface Suggestion {
  shop: SuggestedShop
  services: SuggestedService[]
  total_poisha: number // after the best running offer
  total_minutes: number
  has_offer: boolean
  slots: SuggestedSlot[] // up to 4, inside the chosen part of the day
}

export interface Suggestions {
  items: Suggestion[]
  reason: SuggestionReason | null // null when items is not empty
}

// Up to `limit` shops that offer everything asked for, best first. Public, needs no login.
export async function getSuggestions(params: SuggestionParams): Promise<Suggestions> {
  if (USE_MOCK) {
    const mode = getMockMode()
    if (mode === 'error') throw new ApiError(500, 'mock_error', 'Mock error')
    if (mode === 'empty') return { items: [], reason: 'no_service_match' }
    return mockDelay(() => suggestFromMocks(params))
  }

  const query = new URLSearchParams()
  for (const word of params.services) query.append('service', word)
  if (params.gender) query.set('gender', params.gender)
  if (params.area) query.set('area', params.area)
  if (params.lat !== undefined && params.lng !== undefined) {
    query.set('lat', String(params.lat))
    query.set('lng', String(params.lng))
  }
  if (params.maxTotalPoisha) query.set('max_total_poisha', String(params.maxTotalPoisha))
  if (params.date) query.set('date', params.date)
  if (params.partOfDay) query.set('part_of_day', params.partOfDay)
  if (params.limit) query.set('limit', String(params.limit))
  return apiFetch<Suggestions>(`/assistant/suggestions?${query.toString()}`)
}
