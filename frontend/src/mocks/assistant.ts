// Mock answer for the assistant, built from the shop fixtures (same shape as
// GET /api/v1/assistant/suggestions). Simpler than the backend on purpose: list prices only,
// no offers, and made-up free times. Components never import this file; api/assistant.ts does.
import type {
  AssistantGender,
  PartOfDay,
  SuggestedService,
  Suggestion,
  SuggestionParams,
  Suggestions,
} from '../api/assistant'
import { services, shops } from './shops'
import type { Service, Shop } from './shops'

const DEFAULT_POINT = { latitude: 23.8103, longitude: 90.4125 }
const DHAKA_OFFSET_MINUTES = 6 * 60
const LEAD_MINUTES = 4 * 60

// A few Bengali words and spellings, like the backend table but much shorter.
const ALIASES: Record<string, string> = {
  'hair cut': 'haircut',
  cut: 'haircut',
  'চুল কাটা': 'haircut',
  'দাড়ি': 'beard',
  'ফেসিয়াল': 'facial',
}

// Minutes of the Dhaka day, both ends included.
const WINDOWS: Record<PartOfDay, [number, number]> = {
  any: [9 * 60, 21 * 60],
  morning: [9 * 60, 11 * 60 + 59],
  afternoon: [12 * 60, 16 * 60 + 59],
  evening: [17 * 60, 21 * 60],
}

function compact(text: string): string {
  return text.toLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, '')
}

function wantedKey(word: string): string {
  const plain = word.trim().toLowerCase()
  return compact(ALIASES[plain] ?? plain)
}

function genderFits(wanted: AssistantGender | undefined, category: Shop['gender_category']): boolean {
  return !wanted || wanted === 'unisex' || category === wanted || category === 'unisex'
}

function distanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const toRad = (degrees: number) => (degrees * Math.PI) / 180
  const a =
    Math.sin(toRad(lat2 - lat1) / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(toRad(lon2 - lon1) / 2) ** 2
  return 6371 * 2 * Math.asin(Math.sqrt(a))
}

// The Dhaka clock now: the day "YYYY-MM-DD" and the minute of that day.
function dhakaNow() {
  const shifted = new Date(Date.now() + DHAKA_OFFSET_MINUTES * 60_000)
  return {
    day: shifted.toISOString().slice(0, 10),
    minute: shifted.getUTCHours() * 60 + shifted.getUTCMinutes(),
  }
}

function startsFor(day: string, part: PartOfDay): string[] {
  const now = dhakaNow()
  const [first, to] = WINDOWS[part]
  let from = first
  if (day === now.day) from = Math.max(from, Math.ceil((now.minute + LEAD_MINUTES + 1) / 30) * 30)
  const starts: string[] = []
  for (let minute = from; minute <= to && starts.length < 4; minute += 30) {
    const hh = String(Math.floor(minute / 60)).padStart(2, '0')
    const mm = String(minute % 60).padStart(2, '0')
    starts.push(new Date(`${day}T${hh}:${mm}:00+06:00`).toISOString().replace('.000Z', 'Z'))
  }
  return starts
}

function pickServices(shopServices: Service[], words: string[], gender?: AssistantGender): Service[] | null {
  const chosen = new Map<string, Service>()
  for (const word of words) {
    const key = wantedKey(word)
    const fits = shopServices
      .filter((s) => s.is_active && key !== '' && compact(s.name).includes(key) && genderFits(gender, s.gender_category))
      .sort((a, b) => a.price_poisha - b.price_poisha || a.name.localeCompare(b.name))
    if (fits.length === 0) return null
    chosen.set(fits[0].id, fits[0])
  }
  return [...chosen.values()]
}

export function suggestFromMocks(params: SuggestionParams): Suggestions {
  const day = params.date ?? dhakaNow().day
  const part = params.partOfDay ?? 'any'
  const limit = Math.min(Math.max(params.limit ?? 3, 1), 5)
  const originLat = params.lat ?? DEFAULT_POINT.latitude
  const originLng = params.lng ?? DEFAULT_POINT.longitude
  const area = params.area?.trim().toLowerCase()

  const approved = shops.filter((s) => s.status === 'approved' && genderFits(params.gender, s.gender_category))
  const matched = approved
    .map((shop) => ({
      shop,
      picked: pickServices(
        services.filter((s) => s.shop_id === shop.id),
        params.services,
        params.gender,
      ),
    }))
    .filter((m): m is { shop: Shop; picked: Service[] } => m.picked !== null)
  const inArea = matched.filter((m) => !area || m.shop.area.trim().toLowerCase() === area)
  const priced = inArea
    .map((m) => ({ ...m, total: m.picked.reduce((sum, s) => sum + s.price_poisha, 0) }))
    .filter((m) => !params.maxTotalPoisha || m.total <= params.maxTotalPoisha)

  const withTimes = priced
    .map((m) => ({ ...m, starts: startsFor(day, part) }))
    .filter((m) => m.starts.length > 0)

  if (withTimes.length === 0) {
    const reason =
      matched.length === 0
        ? 'no_service_match'
        : inArea.length === 0
          ? 'no_shop_in_area'
          : priced.length === 0
            ? 'over_budget'
            : 'no_free_slot'
    return { items: [], reason }
  }

  withTimes.sort((a, b) => a.total - b.total || a.shop.name.localeCompare(b.shop.name))
  const items: Suggestion[] = withTimes.slice(0, limit).map(({ shop, picked, total, starts }) => ({
    shop: {
      id: shop.id,
      name: shop.name,
      area: shop.area,
      address: shop.address,
      distance_km: Math.round(distanceKm(originLat, originLng, shop.latitude, shop.longitude) * 10) / 10,
      cover_image_url: shop.cover_image_url,
      is_open_now: true,
      closes_at: '21:00',
      gender_category: shop.gender_category,
      requires_booking_approval: shop.requires_booking_approval,
      allowed_payment_modes: shop.allowed_payment_modes,
      rating_average: shop.rating_average,
      review_count: shop.review_count,
    },
    services: picked.map(
      (s): SuggestedService => ({
        id: s.id,
        name: s.name,
        price_poisha: s.price_poisha,
        duration_minutes: s.duration_minutes,
      }),
    ),
    total_poisha: total,
    total_minutes: picked.reduce((sum, s) => sum + s.duration_minutes, 0),
    has_offer: false,
    slots: starts.map((starts_at) => ({ starts_at, staff_ids: [] })),
  }))
  return { items, reason: null }
}
