import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { NOTIFICATIONS_CHANGED, getUnreadCount } from '../api/notifications'
import type { NotificationRole } from '../api/notifications'
import styles from './NotificationBell.module.css'

// C-08: the bell in the owner and staff headers. It links to the notifications page and shows
// how many are unread. The number is loaded when the page opens, when the route changes, every
// 30 seconds while the tab is visible, and when a notification is read (NOTIFICATIONS_CHANGED).
const REFRESH_MS = 30000

export default function NotificationBell({ role, to }: { role: NotificationRole; to: string }) {
  const { t, i18n } = useTranslation('notifications')
  const { pathname } = useLocation()
  const [unread, setUnread] = useState(0)

  const refresh = useCallback(() => {
    getUnreadCount(role)
      .then(setUnread)
      .catch(() => undefined)
  }, [role])

  // Every route change counts as a good moment to look again.
  useEffect(() => {
    refresh()
  }, [refresh, pathname])

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!document.hidden) refresh()
    }, REFRESH_MS)
    window.addEventListener(NOTIFICATIONS_CHANGED, refresh)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener(NOTIFICATIONS_CHANGED, refresh)
    }
  }, [refresh])

  const locale = i18n.language.startsWith('bn') ? 'bn-BD' : 'en-GB'
  const format = new Intl.NumberFormat(locale)
  const shown = unread > 99 ? `${format.format(99)}+` : format.format(unread)
  const label = unread > 0 ? t('bellUnread', { number: format.format(unread) }) : t('bell')

  return (
    <Link to={to} className={styles.bell} aria-label={label}>
      <svg
        className={styles.icon}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        focusable="false"
      >
        <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
        <path d="M13.73 21a2 2 0 0 1-3.46 0" />
      </svg>
      {unread > 0 && (
        <span className={styles.badge} aria-hidden="true">
          {shown}
        </span>
      )}
    </Link>
  )
}
