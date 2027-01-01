import { useEffect, useRef, useState } from 'react'
import Button from './Button'
import type { ButtonProps } from './Button'
import styles from './HoldButton.module.css'

const HOLD_MS = 900

type Props = Omit<ButtonProps, 'onClick'> & { onConfirm: () => void }

// A button that acts only after being held (mouse, touch, Enter or Space).
export default function HoldButton({ onConfirm, className, children, ...rest }: Props) {
  const [holding, setHolding] = useState(false)
  const timer = useRef(0)

  function stop() {
    window.clearTimeout(timer.current)
    setHolding(false)
  }
  function start() {
    stop()
    setHolding(true)
    timer.current = window.setTimeout(() => {
      setHolding(false)
      onConfirm()
    }, HOLD_MS)
  }
  useEffect(() => () => window.clearTimeout(timer.current), [])

  const isKey = (key: string) => key === 'Enter' || key === ' '

  return (
    <Button
      {...rest}
      className={[styles.hold, holding ? styles.holding : '', className ?? ''].join(' ')}
      onPointerDown={(event) => {
        if (event.button === 0) start()
      }}
      onPointerUp={stop}
      onPointerLeave={stop}
      onPointerCancel={stop}
      onBlur={stop}
      onContextMenu={(event) => event.preventDefault()}
      onKeyDown={(event) => {
        if (!isKey(event.key)) return
        event.preventDefault()
        if (!event.repeat) start()
      }}
      onKeyUp={(event) => {
        if (!isKey(event.key)) return
        event.preventDefault()
        stop()
      }}
      // Screen readers send a plain click and cannot hold. The dialog still protects the action.
      onClick={(event) => {
        if (event.detail === 0) onConfirm()
      }}
    >
      {children}
    </Button>
  )
}
