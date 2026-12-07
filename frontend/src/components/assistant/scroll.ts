// Brings a new answer into view in the scrolling chat. Smooth, unless the visitor prefers less motion.
export function scrollToAnchor(element: HTMLElement | null) {
  if (!element || typeof element.scrollIntoView !== 'function') return
  const calm = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  element.scrollIntoView({ block: 'start', behavior: calm ? 'auto' : 'smooth' })
}
