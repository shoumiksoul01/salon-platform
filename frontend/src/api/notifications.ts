import { DEMO_CUSTOMER_ID, DEMO_OWNER_ID, DEMO_STAFF_USER_ID, notifications } from '../mocks/bookings'
import type { Notification as NotificationRow, NotificationType } from '../mocks/bookings'
import { apiConfigured, apiFetch, apiFetchAll } from './http'
import { getMockMode, mockDelay } from './mock'

// Mock data until VITE_API_URL is set (see http.ts). C-08 is wired: all three functions.
// Pages call the functions below and never import the fixtures.
const USE_MOCK = !apiConfigured

export type { NotificationType }
export type MyNotification = NotificationRow

// The three account areas. The real API needs no role (it answers for the signed-in user);
// the mock data picks the demo person of that role.
export type NotificationRole = 'customer' | 'owner' | 'staff'
const DEMO_USER: Record<NotificationRole, string> = {
  customer: DEMO_CUSTOMER_ID,
  owner: DEMO_OWNER_ID,
  staff: DEMO_STAFF_USER_ID,
}

// Sent on window when something was read, so the bell in a layout loads its number again.
export const NOTIFICATIONS_CHANGED = 'notifications:changed'
const announceChange = () => window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED))

// Ids the demo customer has read during this visit. It resets when the page is reloaded.
const readInMock = new Set<string>()

// The signed-in customer's notifications (CUS-03), newest first.
export async function listMyNotifications(role: NotificationRole = 'customer'): Promise<MyNotification[]> {
  if (USE_MOCK) {
    return mockDelay(() => {
      const mode = getMockMode()
      if (mode === 'error') throw new Error('Mock error: could not load notifications')
      if (mode === 'empty') return []
      return notifications
        .filter((item) => item.user_id === DEMO_USER[role])
        .map((item) => ({ ...item, is_read: item.is_read || readInMock.has(item.id) }))
        .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
    })
  }
  return apiFetchAll<MyNotification>('/me/notifications')
}

export async function markNotificationRead(id: string): Promise<void> {
  if (USE_MOCK) {
    return mockDelay(() => {
      readInMock.add(id)
      announceChange()
    })
  }
  await apiFetch(`/me/notifications/${id}/read`, { method: 'PUT' })
  announceChange()
}

export async function markAllNotificationsRead(role: NotificationRole = 'customer'): Promise<void> {
  if (USE_MOCK) {
    return mockDelay(() => {
      notifications
        .filter((item) => item.user_id === DEMO_USER[role])
        .forEach((item) => readInMock.add(item.id))
      announceChange()
    })
  }
  await apiFetch('/me/notifications/read-all', { method: 'PUT' })
  announceChange()
}

// The number on the bell icon (owner and staff headers).
export async function getUnreadCount(role: NotificationRole = 'customer'): Promise<number> {
  if (USE_MOCK) {
    return mockDelay(() =>
      getMockMode() === 'empty'
        ? 0
        : notifications.filter(
            (item) => item.user_id === DEMO_USER[role] && !item.is_read && !readInMock.has(item.id),
          ).length,
    )
  }
  const answer = await apiFetch<{ unread: number }>('/me/notifications/unread-count')
  return answer.unread
}