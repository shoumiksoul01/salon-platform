import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import styles from './ScissorsLoader.module.css'

export interface ScissorsLoaderProps {
  /** Wait this long before showing it, so quick loads never flash it. */
  delayMs?: number
}

/**
 * A pair of snipping scissors with a "waking up the server" line. Put it under the
 * skeletons of a page that is loading: it stays hidden for the first few seconds and only
 * appears when the wait is long (the free server sleeps and needs up to a minute to start).
 */
export default function ScissorsLoader({ delayMs = 3000 }: ScissorsLoaderProps) {
  const { t } = useTranslation()
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    const timer = window.setTimeout(() => setVisible(true), delayMs)
    return () => window.clearTimeout(timer)
  }, [delayMs])

  if (!visible) return null

  return (
    <div className={styles.wrap} role="status">
      <svg
        className={styles.scissors}
        viewBox="0 0 96 48"
        width="96"
        height="48"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <line className={styles.cut} x1="64" y1="24" x2="94" y2="24" />
        <g className={styles.bladeTop}>
          <circle cx="12" cy="9" r="6" />
          <path d="M16.5 13 L33 24 L60 22" />
        </g>
        <g className={styles.bladeBottom}>
          <circle cx="12" cy="39" r="6" />
          <path d="M16.5 35 L33 24 L60 26" />
        </g>
        <circle cx="33" cy="24" r="1.6" fill="currentColor" stroke="none" />
      </svg>
      <p className={styles.text}>{t('states.wakingUp')}</p>
    </div>
  )
}
