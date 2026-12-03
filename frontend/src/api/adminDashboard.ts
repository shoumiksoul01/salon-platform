import { adminDashboard } from '../mocks/adminDashboard'
import type { AdminDashboard } from '../mocks/adminDashboard'
import { apiConfigured, apiFetch } from './http'
import { getMockMode, mockDelay } from './mock'

export type { AdminDashboard, MonthlyStat, TopShop } from '../mocks/adminDashboard'

// Mock data until VITE_API_URL is set (see http.ts). Real mode: GET /admin/dashboard (FR-10.4).
const USE_MOCK = !apiConfigured

export async function getAdminDashboard(): Promise<AdminDashboard> {
  if (!USE_MOCK) return apiFetch<AdminDashboard>('/admin/dashboard')
  return mockDelay(() => {
    const mode = getMockMode()
    if (mode === 'error') throw new Error('Mock error')
    if (mode === 'empty') {
      return {
        total_shops: 0,
        pending_shops: 0,
        total_users: 0,
        total_bookings: 0,
        total_revenue_poisha: 0,
        monthly: [],
        top_shops: [],
      }
    }
    return adminDashboard
  })
}
