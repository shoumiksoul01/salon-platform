import { DEMO_SHOP_ID } from '../mocks/bookings'
import { services as serviceFixtures } from '../mocks/shops'
import type { GenderCategory, Service } from '../mocks/shops'
import { apiConfigured, apiFetch, apiFetchAll } from './http'
import { getMockMode, mockDelay } from './mock'

// Mock data until VITE_API_URL points at the backend (FR-01.2 is wired).
// Pages call the functions below and never import the fixtures.
const USE_MOCK = !apiConfigured

export type { GenderCategory, Service }

// What the owner types in the service form. Money is integer poisha (100 poisha = 1 taka).
export interface ServiceInput {
  name: string
  price_poisha: number
  duration_minutes: number
  gender_category: GenderCategory
  image_urls: string[]
}

export const MAX_SERVICE_IMAGES = 3
export const MAX_IMAGE_BYTES = 2 * 1024 * 1024
export const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp']

// The mock keeps changes in memory only, so they reset when the page is reloaded.
let mockServices: Service[] | null = null

function store(): Service[] {
  if (!mockServices) {
    mockServices = serviceFixtures
      .filter((service) => service.shop_id === DEMO_SHOP_ID)
      .map((service) => ({ ...service, image_urls: [...service.image_urls] }))
  }
  return mockServices
}

// The services of the owner's shop (active and inactive).
export async function listServices(): Promise<Service[]> {
  if (USE_MOCK) {
    return mockDelay(() => {
      const mode = getMockMode()
      if (mode === 'error') throw new Error('Mock error: could not load the services')
      if (mode === 'empty') return []
      return store().map((service) => ({ ...service }))
    })
  }
  return apiFetchAll<Service>('/shops/me/services')
}

export async function createService(input: ServiceInput): Promise<Service> {
  if (USE_MOCK) {
    return mockDelay(() => {
      const service: Service = {
        id: crypto.randomUUID(),
        shop_id: DEMO_SHOP_ID,
        ...input,
        image_urls: [...input.image_urls],
        is_active: true,
      }
      store().push(service)
      return { ...service }
    })
  }
  return apiFetch<Service>('/shops/me/services', { method: 'POST', body: input })
}

export async function updateService(id: string, input: ServiceInput): Promise<Service> {
  if (USE_MOCK) {
    return mockDelay(() => {
      const service = store().find((item) => item.id === id)
      if (!service) throw new Error('Service not found')
      Object.assign(service, input, { image_urls: [...input.image_urls] })
      return { ...service }
    })
  }
  return apiFetch<Service>(`/shops/me/services/${id}`, { method: 'PATCH', body: input })
}

// Deactivating hides the service from customers. Old bookings keep it.
export async function setServiceActive(id: string, isActive: boolean): Promise<Service> {
  if (USE_MOCK) {
    return mockDelay(() => {
      const service = store().find((item) => item.id === id)
      if (!service) throw new Error('Service not found')
      service.is_active = isActive
      return { ...service }
    })
  }
  return apiFetch<Service>(`/shops/me/services/${id}`, {
    method: 'PATCH',
    body: { is_active: isActive },
  })
}

// The mock turns the picture into a data URL. The real API uploads it to storage
// and returns its public URL, so the page only ever deals with a string.
export async function uploadServiceImage(file: File): Promise<string> {
  if (!USE_MOCK) {
    const form = new FormData()
    form.append('file', file)
    const saved = await apiFetch<{ url: string }>('/shops/me/services/images', {
      method: 'POST',
      form,
    })
    return saved.url
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(new Error('Could not read the picture'))
    reader.readAsDataURL(file)
  })
}
