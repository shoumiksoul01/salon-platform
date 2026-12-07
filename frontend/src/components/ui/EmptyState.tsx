import type { ReactNode } from 'react'
import styles from './EmptyState.module.css'

export interface EmptyStateProps {
  title: string
  description?: string
  /** A decorative emoji or icon. It is hidden from screen readers. */
  icon?: ReactNode
  /** Usually a Button, such as "Clear filters". */
  action?: ReactNode
  /** A small gold drawing of a mirror, scissors and a spark above the title (customer pages). */
  illustration?: boolean
}

function Drawing() {
  return (
    <svg
      className={styles.art}
      viewBox="0 0 96 96"
      width="88"
      height="88"
      fill="none"
      stroke="currentColor"
      strokeWidth="3"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <ellipse cx="48" cy="36" rx="19" ry="25" />
      <ellipse cx="48" cy="36" rx="14" ry="20" strokeOpacity="0.35" />
      <path d="M38 24 a12 14 0 0 1 8 -7" strokeOpacity="0.6" />
      <path d="M48 61 V84" strokeWidth="7" />
      <path d="M80 12 l2 5 5 2 -5 2 -2 5 -2 -5 -5 -2 5 -2 z" />
      <g transform="translate(6 66) scale(0.5)">
        <circle cx="12" cy="9" r="6" />
        <circle cx="12" cy="39" r="6" />
        <path d="M16.5 13 L33 24 L60 22 M16.5 35 L33 24 L60 26" />
      </g>
    </svg>
  )
}

export default function EmptyState({
  title,
  description,
  icon,
  action,
  illustration = false,
}: EmptyStateProps) {
  return (
    <div className={styles.empty}>
      {!icon && illustration && <Drawing />}
      {icon && (
        <span className={styles.icon} aria-hidden="true">
          {icon}
        </span>
      )}
      <p className={styles.title}>{title}</p>
      {description && <p className={styles.description}>{description}</p>}
      {action}
    </div>
  )
}