import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '../ui'
import { ASSISTANT_OPEN_EVENT, isAssistantEnabled } from './enabled'
import FindFlow from './FindFlow'
import FaqFlow from './FaqFlow'
import MessageBubble from './MessageBubble'
import { useAssistant } from './useAssistant'
import styles from './ChatWidget.module.css'

// The round chat button and its panel. Mounted once in PublicLayout and CustomerLayout.
// Renders nothing (and touches no storage) when the assistant is switched off.
export default function ChatWidget() {
  if (!isAssistantEnabled()) return null
  return <Widget />
}

// The hour in Dhaka, whatever the visitor's clock says, as a greeting key.
function helloKey(): 'morning' | 'afternoon' | 'evening' | 'other' {
  const hour = Number(
    new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Dhaka', hour: 'numeric', hourCycle: 'h23' }).format(new Date()),
  )
  if (hour >= 5 && hour < 12) return 'morning'
  if (hour >= 12 && hour < 17) return 'afternoon'
  if (hour >= 17 && hour < 21) return 'evening'
  return 'other'
}

function Widget() {
  const { t } = useTranslation('assistant')
  const { state, go, restart, answer, jump, back, pickTime, finish } = useAssistant()
  const [open, setOpen] = useState(false)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)

  // Other parts of the site (the home page) can ask for the chat to open.
  useEffect(() => {
    const openChat = () => setOpen(true)
    window.addEventListener(ASSISTANT_OPEN_EVENT, openChat)
    return () => window.removeEventListener(ASSISTANT_OPEN_EVENT, openChat)
  }, [])

  // Focus moves into the panel when it opens; closing returns it to the round button.
  useEffect(() => {
    if (open) panelRef.current?.focus()
  }, [open])

  function close() {
    setOpen(false)
    buttonRef.current?.focus()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape' && open) {
      event.stopPropagation()
      close()
    }
  }

  return (
    <div className={styles.root} onKeyDown={handleKeyDown}>
      {open && (
        <div
          ref={panelRef}
          id="assistant-panel"
          role="dialog"
          aria-label={t('title')}
          tabIndex={-1}
          className={styles.panel}
        >
          <div className={styles.header}>
            <h2 className={styles.title}>{t('title')}</h2>
            <Button variant="ghost" onClick={restart}>
              {t('restart')}
            </Button>
            <Button variant="ghost" onClick={close}>
              {t('close')}
            </Button>
          </div>

          <div className={styles.messages} aria-live="polite">
            {state.view === 'home' ? (
              <>
                <MessageBubble>
                  <strong>{t(`hello.${helloKey()}`)}</strong> {t('greeting')}
                </MessageBubble>
                <div className={styles.choices}>
                  <Button variant="secondary" onClick={() => go('find')}>
                    {t('find')}
                  </Button>
                  <Button variant="secondary" onClick={() => go('faq')}>
                    {t('faq')}
                  </Button>
                </div>
              </>
            ) : state.view === 'find' ? (
              <FindFlow
                state={state}
                answer={answer}
                jump={jump}
                back={back}
                pickTime={pickTime}
                finish={finish}
                restart={() => {
                  restart()
                  go('find')
                }}
                onAsk={() => go('faq')}
                onNavigate={close}
              />
            ) : state.view === 'faq' ? (
              <FaqFlow onNavigate={close} />
            ) : null}
          </div>

          <p className={styles.footer}>{t('footer')}</p>
        </div>
      )}

      <button
        ref={buttonRef}
        type="button"
        className={styles.fab}
        aria-label={open ? t('close') : t('open')}
        aria-expanded={open}
        aria-controls="assistant-panel"
        onClick={() => (open ? close() : setOpen(true))}
      >
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M4 5h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H9l-4 3.5V17H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1Z"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinejoin="round"
          />
        </svg>
      </button>
    </div>
  )
}
