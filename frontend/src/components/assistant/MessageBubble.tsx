import type { ReactNode } from 'react'
import styles from './ChatWidget.module.css'

interface MessageBubbleProps {
  from?: 'bot' | 'user'
  children: ReactNode
}

// A message from the assistant has a small round icon beside it; the customer's reply does not.
export default function MessageBubble({ from = 'bot', children }: MessageBubbleProps) {
  if (from === 'user') return <div className={styles.user}>{children}</div>
  return (
    <div className={styles.botRow}>
      <span className={styles.avatar} aria-hidden="true">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
          <path
            d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinejoin="round"
          />
        </svg>
      </span>
      <div className={styles.bot}>{children}</div>
    </div>
  )
}

// Three moving dots after a waiting message. They stand still when the visitor prefers less motion.
export function TypingDots() {
  return (
    <span className={styles.dots} aria-hidden="true">
      <span />
      <span />
      <span />
    </span>
  )
}
