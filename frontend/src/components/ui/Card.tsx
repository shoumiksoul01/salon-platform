import type { ElementType, HTMLAttributes, PointerEvent } from 'react'
import styles from './Card.module.css'

export interface CardProps extends HTMLAttributes<HTMLElement> {
  as?: 'div' | 'article' | 'section' | 'li'
  /** Default true. Turn off for cards whose content (an image, say) touches the edges. */
  padded?: boolean
  /** Adds a hover shadow. Use for cards that are wrapped in a link. */
  interactive?: boolean
}

export default function Card({
  as = 'div',
  padded = true,
  interactive = false,
  className,
  children,
  onPointerMove,
  ...rest
}: CardProps) {
  const Tag: ElementType = as
  const classes = [
    styles.card,
    padded ? styles.padded : '',
    interactive ? styles.interactive : '',
    className ?? '',
  ]
    .filter(Boolean)
    .join(' ')

  // Interactive cards get a soft gold light that follows the mouse (see Card.module.css).
  // Touch has no hover, so only a mouse moves it.
  function handlePointerMove(event: PointerEvent<HTMLElement>) {
    onPointerMove?.(event)
    if (!interactive || event.pointerType !== 'mouse') return
    const box = event.currentTarget.getBoundingClientRect()
    event.currentTarget.style.setProperty('--mx', `${event.clientX - box.left}px`)
    event.currentTarget.style.setProperty('--my', `${event.clientY - box.top}px`)
  }

  return (
    <Tag className={classes} onPointerMove={handlePointerMove} {...rest}>
      {children}
    </Tag>
  )
}