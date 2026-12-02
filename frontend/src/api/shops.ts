import {
  offerServices,
  offers,
  reviews,
  services,
  shopWorkingHours,
  shops,
  type Offer,
  type Review,
  type Service,
  type Shop,
  type ShopWorkingHours,
} from '../mocks/shops'
import { apiConfigured, apiFetch } from './http'
import { getMockMode, mockDelay } from './mock'

// true = use the fixtures in src/mocks/. The owner of this feature sets it to
// false in the wire-up commit. Pages call the functions below and never
// import the fixtures.
const USE_MOCK = true

// FR-02.1: the nearby list uses the real API as soon as VITE_API_URL is set (see http.ts).
const USE_MOCK_NEARBY = !apiConfigured

// Until the browser location is used, "nearby" is measured from central Dhaka.
const DEFAULT_POINT = { latitude: 23.8103, longitude: 90.4125 }

// The public API never sends owner_id.
export interface NearbyShop extends Omit<Shop, 'owner_id'> {
  distance_km: number
  // Shown on the home page card. Optional until the real endpoint returns them.
  from_price_poisha?: number | null
  is_open_now?: boolean
  closes_at?: string | null // "HH:MM" today, only when the shop is open now
}

export interface FeaturedOffer extends Offer {
  shop_name: string
  service_ids?: string[] // services the offer covers, used to start a booking from the card
}

export type ShopSort = 'distance' | 'rating' | 'price'

// 0 or '' means "no filter". Money is in integer poisha.
export interface ShopFilters {
  q: string
  gender: Shop['gender_category'] | ''
  minRating: number
  maxDistanceKm: number
  maxFromPricePoisha: number
  hasOffer: boolean
  openNow: boolean
  sort: ShopSort
}

export interface ShopResult extends NearbyShop {
  from_price_poisha: number | null
  has_offer: boolean
  is_open_now: boolean
}

// An offer with the ids of the services it applies to.
export interface ShopOffer extends Offer {
  service_ids: string[]
}

// Everything the shop details page (PUB-04) needs, in one call.
export interface ShopDetails {
  shop: Shop
  working_hours: ShopWorkingHours[]
  services: Service[]
  offers: ShopOffer[]
  reviews: Review[]
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(path)
  if (!response.ok) throw new Error(`Request failed: ${response.status}`)
  return (await response.json()) as T
}

function distanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const toRad = (degrees: number) => (degrees * Math.PI) / 180
  const dLat = toRad(lat2 - lat1)
  const dLon = toRad(lon2 - lon1)
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2
  return 6371 * 2 * Math.asin(Math.sqrt(a))
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

// Day of week (0 = Sunday) and minutes since midnight, in Dhaka time.
function dhakaNow(): { day: number; minutes: number } {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Dhaka',
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date())
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? ''
  return {
    day: WEEKDAYS.indexOf(get('weekday')),
    minutes: Number(get('hour')) * 60 + Number(get('minute')),
  }
}

function toMinutes(time: string): number {
  const [hours, minutes] = time.split(':').map(Number)
  return hours * 60 + minutes
}

// Today's closing time ("HH:MM") when the shop is open right now, otherwise null.
function closesAtIfOpen(shopId: string, now: { day: number; minutes: number }): string | null {
  const row = shopWorkingHours.find(
    (item) => item.shop_id === shopId && item.day_of_week === now.day,
  )
  if (!row || row.is_closed || !row.opens_at || !row.closes_at) return null
  const open = now.minutes >= toMinutes(row.opens_at) && now.minutes < toMinutes(row.closes_at)
  return open ? row.closes_at : null
}

function isOpenNow(shopId: string, now: { day: number; minutes: number }): boolean {
  return closesAtIfOpen(shopId, now) !== null
}

function sortResults(list: ShopResult[], sort: ShopSort): ShopResult[] {
  return [...list].sort((a, b) => {
    if (sort === 'rating') {
      return b.rating_average - a.rating_average || a.distance_km - b.distance_km
    }
    if (sort === 'price') {
      return (
        (a.from_price_poisha ?? Infinity) - (b.from_price_poisha ?? Infinity) ||
        a.distance_km - b.distance_km
      )
    }
    return a.distance_km - b.distance_km
  })
}

export async function listNearbyShops(limit = 6): Promise<NearbyShop[]> {
  if (!USE_MOCK_NEARBY) return apiFetch<NearbyShop[]>(`/shops/nearby?limit=${limit}`)

  return mockDelay<NearbyShop[]>(() => {
    const mode = getMockMode()
    if (mode === 'error') throw new Error('Mock error')
    if (mode === 'empty') return []
    const now = dhakaNow()
    const activeServices = services.filter((service) => service.is_active)
    return shops
      .filter((shop) => shop.status === 'approved')
      .map((shop) => {
        const prices = activeServices
          .filter((service) => service.shop_id === shop.id)
          .map((service) => service.price_poisha)
        const closesAt = closesAtIfOpen(shop.id, now)
        return {
          ...shop,
          from_price_poisha: prices.length > 0 ? Math.min(...prices) : null,
          is_open_now: closesAt !== null,
          closes_at: closesAt,
          distance_km:
            Math.round(
              distanceKm(
                DEFAULT_POINT.latitude,
                DEFAULT_POINT.longitude,
                shop.latitude,
                shop.longitude,
              ) * 10,
            ) / 10,
        }
      })
      .sort((a, b) => a.distance_km - b.distance_km)
      .slice(0, limit)
  })
}

export async function listFeaturedOffers(limit = 4): Promise<FeaturedOffer[]> {
  if (!USE_MOCK) return getJson<FeaturedOffer[]>(`/api/v1/offers/featured?limit=${limit}`)

  return mockDelay<FeaturedOffer[]>(() => {
    const mode = getMockMode()
    if (mode === 'error') throw new Error('Mock error')
    if (mode === 'empty') return []
    const approved = new Map(
      shops.filter((shop) => shop.status === 'approved').map((shop) => [shop.id, shop.name]),
    )
    const nowMs = Date.now()
    // Offers that have already ended are not featured.
    return offers
      .filter(
        (offer) =>
          offer.is_active && approved.has(offer.shop_id) && Date.parse(offer.ends_at) > nowMs,
      )
      .map((offer) => ({
        ...offer,
        shop_name: approved.get(offer.shop_id) ?? '',
        service_ids: offerServices
          .filter((link) => link.offer_id === offer.id)
          .map((link) => link.service_id),
      }))
      .slice(0, limit)
  })
}

export async function searchShops(filters: ShopFilters): Promise<ShopResult[]> {
  if (!USE_MOCK) {
    const params = new URLSearchParams()
    if (filters.q) params.set('q', filters.q)
    if (filters.gender) params.set('gender', filters.gender)
    if (filters.minRating) params.set('min_rating', String(filters.minRating))
    if (filters.maxDistanceKm) params.set('max_distance_km', String(filters.maxDistanceKm))
    if (filters.maxFromPricePoisha) {
      params.set('max_from_price_poisha', String(filters.maxFromPricePoisha))
    }
    if (filters.hasOffer) params.set('has_offer', 'true')
    if (filters.openNow) params.set('open_now', 'true')
    params.set('sort', filters.sort)
    return getJson<ShopResult[]>(`/api/v1/shops?${params.toString()}`)
  }

  return mockDelay<ShopResult[]>(() => {
    const mode = getMockMode()
    if (mode === 'error') throw new Error('Mock error')
    if (mode === 'empty') return []

    const now = dhakaNow()
    const needle = filters.q.trim().toLowerCase()
    const activeServices = services.filter((service) => service.is_active)
    const offerShopIds = new Set(
      offers.filter((offer) => offer.is_active).map((offer) => offer.shop_id),
    )

    const results: ShopResult[] = []
    for (const shop of shops) {
      if (shop.status !== 'approved') continue

      const own = activeServices.filter((service) => service.shop_id === shop.id)
      const prices = own.map((service) => service.price_poisha)
      const result: ShopResult = {
        ...shop,
        distance_km:
          Math.round(
            distanceKm(
              DEFAULT_POINT.latitude,
              DEFAULT_POINT.longitude,
              shop.latitude,
              shop.longitude,
            ) * 10,
          ) / 10,
        from_price_poisha: prices.length > 0 ? Math.min(...prices) : null,
        has_offer: offerShopIds.has(shop.id),
        is_open_now: isOpenNow(shop.id, now),
      }

      if (needle) {
        const haystack = [shop.name, shop.area, shop.city, ...own.map((service) => service.name)]
        if (!haystack.some((text) => text.toLowerCase().includes(needle))) continue
      }
      // A "women" filter also keeps unisex shops, and the same for "men".
      if (
        filters.gender &&
        shop.gender_category !== filters.gender &&
        shop.gender_category !== 'unisex'
      ) {
        continue
      }
      if (filters.minRating && shop.rating_average < filters.minRating) continue
      if (filters.maxDistanceKm && result.distance_km > filters.maxDistanceKm) continue
      if (
        filters.maxFromPricePoisha &&
        (result.from_price_poisha === null ||
          result.from_price_poisha > filters.maxFromPricePoisha)
      ) {
        continue
      }
      if (filters.hasOffer && !result.has_offer) continue
      if (filters.openNow && !result.is_open_now) continue

      results.push(result)
    }
    return sortResults(results, filters.sort)
  })
}

// Returns null when the shop does not exist or is not approved (the page shows "not found").
export async function getShopDetails(shopId: string): Promise<ShopDetails | null> {
  if (!USE_MOCK) {
    const response = await fetch(`/api/v1/shops/${shopId}`)
    if (response.status === 404) return null
    if (!response.ok) throw new Error(`Request failed: ${response.status}`)
    return (await response.json()) as ShopDetails
  }

  return mockDelay<ShopDetails | null>(() => {
    const mode = getMockMode()
    if (mode === 'error') throw new Error('Mock error')
    if (mode === 'empty') return null

    const shop = shops.find((item) => item.id === shopId && item.status === 'approved')
    if (!shop) return null

    return {
      shop,
      working_hours: shopWorkingHours
        .filter((row) => row.shop_id === shop.id)
        .sort((a, b) => a.day_of_week - b.day_of_week),
      services: services.filter((service) => service.shop_id === shop.id && service.is_active),
      offers: offers
        .filter((offer) => offer.shop_id === shop.id && offer.is_active)
        .map((offer) => ({
          ...offer,
          service_ids: offerServices
            .filter((link) => link.offer_id === offer.id)
            .map((link) => link.service_id),
        })),
      reviews: reviews
        .filter((review) => review.shop_id === shop.id)
        .sort((a, b) => b.created_at.localeCompare(a.created_at)),
    }
  })
}