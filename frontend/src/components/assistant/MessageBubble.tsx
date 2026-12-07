import type { ReactNode } from 'react'
import styles from './ChatWidget.module.css'

interface MessageBubbleProps {
  from?: 'bot' | 'user'
  children: ReactNode
}

export default function MessageBubble({ from = 'bot', children }: MessageBubbleProps) {
  return <div className={from === 'bot' ? styles.bot : styles.user}>{children}</div>
}
