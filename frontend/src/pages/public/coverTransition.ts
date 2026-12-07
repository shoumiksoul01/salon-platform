import type { MouseEvent } from 'react'

// Shop card to shop page: the cover photo of the clicked card grows into the page header.
// Only the clicked card gets the transition name (two elements with the same name would
// cancel the transition). The shop page gives its header photo the same name in its CSS.
export const COVER_TRANSITION_NAME = 'shop-cover'

export function markCoverForTransition(event: MouseEvent<HTMLElement>) {
  const card = event.currentTarget.closest('[data-shop-card]')
  const cover = card?.querySelector<HTMLElement>('[data-shop-cover]')
  cover?.style.setProperty('view-transition-name', COVER_TRANSITION_NAME)
}
