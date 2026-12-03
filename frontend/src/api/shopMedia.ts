import { shopImages, shopTours, type ShopImage } from '../mocks/shopMedia'
import { apiConfigured, apiFetch } from './http'
import { getMockMode, mockDelay } from './mock'

// Mock data until VITE_API_URL is set (see http.ts). Real mode: GET /shops/{id}/media (FR-02.3).
// Pages call the functions below and never import the fixtures.
const USE_MOCK = !apiConfigured

export interface ShopMedia {
  images: ShopImage[]
  tour_url: string | null
}

export async function getShopMedia(shopId: string): Promise<ShopMedia> {
  if (!USE_MOCK) return apiFetch<ShopMedia>(`/shops/${shopId}/media`)

  return mockDelay<ShopMedia>(() => {
    const mode = getMockMode()
    if (mode === 'error') throw new Error('Mock error')
    if (mode === 'empty') return { images: [], tour_url: null }

    return {
      images: shopImages
        .filter((image) => image.shop_id === shopId)
        .sort((a, b) => a.sort_order - b.sort_order),
      tour_url: shopTours.find((tour) => tour.shop_id === shopId)?.tour_url ?? null,
    }
  })
}