import { useId } from 'react'

// A star inside a 16 by 16 box.
const STAR_POINTS = '8,1 10.2,5.8 15.3,6.3 11.4,9.7 12.6,14.8 8,12.1 3.4,14.8 4.6,9.7 0.7,6.3 5.8,5.8'

export interface StarRatingProps {
  /** 0 to 5. A part of a star is filled when the number has decimals (4.5 fills four and a half). */
  value: number
  /** Height of one star in pixels. */
  size?: number
}

/**
 * Five drawn stars, gold for the rating and grey for the rest. It is only a picture:
 * put the rating in words (aria-label or text) next to it for screen readers.
 */
export default function StarRating({ value, size = 16 }: StarRatingProps) {
  const id = useId().replace(/:/g, '')
  const stars = [0, 1, 2, 3, 4]
  return (
    <svg
      viewBox="0 0 80 16"
      width={size * 5}
      height={size}
      aria-hidden="true"
      focusable="false"
      style={{ flex: 'none', verticalAlign: 'middle' }}
    >
      <defs>
        {stars.map((index) => {
          const filled = Math.min(1, Math.max(0, value - index))
          return (
            <linearGradient key={index} id={`${id}-${index}`} x1="0" x2="1" y1="0" y2="0">
              <stop offset={filled} style={{ stopColor: 'var(--color-primary)' }} />
              <stop offset={filled} style={{ stopColor: 'var(--color-border-strong)' }} />
            </linearGradient>
          )
        })}
      </defs>
      {stars.map((index) => (
        <polygon
          key={index}
          points={STAR_POINTS}
          transform={`translate(${index * 16} 0)`}
          fill={`url(#${id}-${index})`}
          strokeLinejoin="round"
        />
      ))}
    </svg>
  )
}
