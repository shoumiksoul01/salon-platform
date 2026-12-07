import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Badge, Button, EmptyState, Skeleton } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { listMyNotifications, markAllNotificationsRead, markNotificationRead } from '../../api/notifications'
import type { MyNotification, NotificationRole } from '../../api/notifications'
import styles from './NotificationsPage.module.css'

// CUS-03 and C-08: Notifications. The fixtures store a type and parameters only,
// so the text is built here with i18n (area "notifications").
// One page serves the three account areas: /me/notifications (customer),
// /owner/notifications and /staff/notifications. The role comes from the address. Owners and
// staff get their own wording (`roleText`), because the customer texts say "your booking".

const QUEUE_TYPES = ['queue_turn_near', 'queue_wait_changed']

// The loaders are declared outside the component, so useAsync gets a stable function.
const loaders: Record<NotificationRole, () => Promise<MyNotification[]>> = {
  customer: () => listMyNotifications('customer'),
  owner: () => listMyNotifications('owner'),
  staff: () => listMyNotifications('staff'),
}

function roleOf(pathname: string): NotificationRole {
  if (pathname.startsWith('/owner')) return 'owner'
  if (pathname.startsWith('/staff')) return 'staff'
  return 'customer'
}

// Where a click on a notification goes (null = stay on the page).
function targetFor(role: NotificationRole, item: MyNotification): string | null {
  if (role === 'owner') {
    if (item.type === 'review_received') return '/owner/reviews'
    return item.booking_id ? '/owner/bookings' : null
  }
  if (role === 'staff') return item.booking_id ? '/staff' : null
  if (QUEUE_TYPES.includes(item.type)) return '/me/queue'
  return item.booking_id ? '/me/bookings' : null
}

const dhakaDay = (date: Date) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Dhaka' }).format(date)

function relativeTime(iso: string, locale: string): string {
  const formatter = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' })
  const minutes = Math.round((Date.parse(iso) - Date.now()) / 60000)
  if (Math.abs(minutes) < 60) return formatter.format(minutes, 'minute')
  const hours = Math.round(minutes / 60)
  if (Math.abs(hours) < 24) return formatter.format(hours, 'hour')
  return formatter.format(Math.round(minutes / 1440), 'day')
}

function Loading({ label }: { label: string }) {
  return (
    <ul className={styles.list} role="status" aria-busy="true" aria-label={label}>
      {[1, 2, 3, 4].map((n) => (
        <li key={n} className={styles.skeletonItem}>
          <Skeleton width="85%" height="1.25rem" />
          <Skeleton width="30%" />
        </li>
      ))}
    </ul>
  )
}

function Lists({ loaded, role }: { loaded: MyNotification[]; role: NotificationRole }) {
  const { t, i18n } = useTranslation('notifications')
  const navigate = useNavigate()
  const locale = i18n.language.startsWith('bn') ? 'bn-BD' : 'en-GB'
  const number = new Intl.NumberFormat(locale)
  const money = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 })

  // Reading one notification changes only that row. We keep the changed list here,
  // so the badges and the counter update at once without loading everything again.
  const [items, setItems] = useState(loaded)
  const unread = items.filter((item) => !item.is_read).length

  const today = dhakaDay(new Date())
  const groups = [
    { key: 'today', list: items.filter((item) => dhakaDay(new Date(item.created_at)) === today) },
    { key: 'earlier', list: items.filter((item) => dhakaDay(new Date(item.created_at)) !== today) },
  ].filter((group) => group.list.length > 0)

  function textFor(item: MyNotification): string {
    const values: Record<string, string | number> = { ...item.params }
    if (typeof item.params.amount_poisha === 'number') values.amount = money.format(item.params.amount_poisha / 100)
    if (typeof item.params.position === 'number') values.position = number.format(item.params.position)
    if (typeof item.params.minutes === 'number') values.minutes = number.format(item.params.minutes)
    // i18next takes the first key that exists. A type with no text of its own shows "other".
    const keys =
      role === 'customer'
        ? [`text.${item.type}`, 'text.other']
        : [`roleText.${role}.${item.type}`, `roleText.${role}.other`]
    return t(keys, values)
  }

  function open(item: MyNotification) {
    if (!item.is_read) {
      setItems((previous) => previous.map((row) => (row.id === item.id ? { ...row, is_read: true } : row)))
      markNotificationRead(item.id).catch(() => undefined)
    }
    const target = targetFor(role, item)
    if (target) navigate(target)
  }

  function markAll() {
    setItems((previous) => previous.map((row) => ({ ...row, is_read: true })))
    markAllNotificationsRead(role).catch(() => undefined)
  }

  if (items.length === 0) {
    return <EmptyState illustration title={t('emptyTitle')} description={t(role === 'customer' ? 'emptyText' : `roleEmptyText.${role}`)} />
  }

  return (
    <>
      <div className={styles.toolbar}>
        <p className={styles.status} role="status">
          {unread > 0 ? t('unread', { count: number.format(unread) }) : t('allRead')}
        </p>
        <Button variant="secondary" onClick={markAll} disabled={unread === 0}>
          {t('markAll')}
        </Button>
      </div>

      {groups.map((group) => (
        <section key={group.key} aria-labelledby={`group-${group.key}`}>
          <h2 id={`group-${group.key}`} className={styles.groupTitle}>
            {t(group.key)}
          </h2>
          <ul className={styles.list}>
            {group.list.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className={item.is_read ? styles.item : `${styles.item} ${styles.unread}`}
                  onClick={() => open(item)}
                >
                  <span className={styles.text}>{textFor(item)}</span>
                  <span className={styles.meta}>
                    {!item.is_read && <Badge variant="primary">{t('new')}</Badge>}
                    <time dateTime={item.created_at}>{relativeTime(item.created_at, locale)}</time>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  )
}

export default function NotificationsPage() {
  const { t } = useTranslation(['notifications', 'common'])
  const role = roleOf(useLocation().pathname)
  const { state, retry } = useAsync(loaders[role])

  return (
    <div className={styles.page}>
      <h1 className={styles.title}>{t('title')}</h1>

      {state.status === 'loading' && <Loading label={t('loading')} />}

      {state.status === 'error' && (
        <>
          <p className={styles.status} role="alert">
            {t('common:states.error')}
          </p>
          <div>
            <Button variant="secondary" onClick={retry}>
              {t('common:actions.retry')}
            </Button>
          </div>
        </>
      )}

      {state.status === 'ready' && <Lists loaded={state.data} role={role} />}
    </div>
  )
}