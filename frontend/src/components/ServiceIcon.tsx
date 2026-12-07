import type { ReactNode } from 'react'

export type ServiceIconKind =
  | 'scissors'
  | 'razor'
  | 'nails'
  | 'face'
  | 'makeup'
  | 'dryer'
  | 'color'
  | 'spa'
  | 'pin'
  | 'sparkle'

// The order matters: "hair colour" and "hair spa" must match before the plain "hair" words.
const RULES: Array<[RegExp, ServiceIconKind]> = [
  [/beard|shave|mustache|moustache|দাড়ি|শেভ|গোঁফ/i, 'razor'],
  [/nail|mani|pedi|polish|নখ|ম্যানি|পেডি/i, 'nails'],
  [/colou?r|dye|highlight|balayage|রং|রঙ|কালার|হাইলাইট/i, 'color'],
  [/spa|massage|keratin|rebond|smooth|treatment|স্পা|ম্যাসাজ|কেরাটিন/i, 'spa'],
  [/facial|face|skin|clean.?up|bleach|threading|ফেসিয়াল|ত্বক|ফেস|ব্লিচ/i, 'face'],
  [/makeup|make-up|bridal|bride|party|মেকআপ|ব্রাইডাল|কনে/i, 'makeup'],
  [/blow|dry|style|styling|wash|straighten|curl|ব্লো|স্টাইল|ওয়াশ/i, 'dryer'],
  [/hair|cut|trim|চুল|কাট|ট্রিম/i, 'scissors'],
]

/** Picks an icon from the words of a service name (English or Bengali). */
export function iconKindFor(text: string): ServiceIconKind {
  for (const [pattern, kind] of RULES) {
    if (pattern.test(text)) return kind
  }
  return 'sparkle'
}

const DRAWINGS: Record<ServiceIconKind, ReactNode> = {
  scissors: (
    <>
      <circle cx="6" cy="6" r="2.6" />
      <circle cx="6" cy="18" r="2.6" />
      <path d="M8 7.6 L20 16.5 M8 16.4 L20 7.5" />
    </>
  ),
  razor: (
    <>
      <path d="M4 16 L14 6 L18 10 L8 20 Z" />
      <path d="M18 10 L21 7" />
    </>
  ),
  nails: (
    <>
      <rect x="9" y="3" width="6" height="6" rx="1" />
      <path d="M8 11 h8 v8 a2 2 0 0 1 -2 2 h-4 a2 2 0 0 1 -2 -2 z" />
    </>
  ),
  face: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M8 14 q4 4 8 0" />
      <path d="M9 9.5 h.01 M15 9.5 h.01" />
    </>
  ),
  makeup: (
    <>
      <rect x="9" y="12" width="6" height="9" rx="1" />
      <path d="M10 12 V7 l4 -3 v8" />
    </>
  ),
  dryer: (
    <>
      <circle cx="9" cy="9" r="6" />
      <path d="M15 9 h6 M8 15 l-2 6 h4 l1 -6" />
    </>
  ),
  color: <path d="M12 3 C12 3 5 11 5 15 a7 7 0 0 0 14 0 C19 11 12 3 12 3 z" />,
  spa: (
    <>
      <path d="M5 19 C5 9 11 4 20 4 C20 13 15 19 5 19 z" />
      <path d="M5 19 L13 11" />
    </>
  ),
  pin: (
    <>
      <path d="M12 21 C12 21 5 14 5 9 a7 7 0 0 1 14 0 c0 5 -7 12 -7 12 z" />
      <circle cx="12" cy="9" r="2.5" />
    </>
  ),
  sparkle: <path d="M12 3 l2 6 6 2 -6 2 -2 6 -2 -6 -6 -2 6 -2 z" />,
}

export interface ServiceIconProps {
  /** A service name or search word: the icon is chosen from it. */
  text?: string
  /** Or choose the icon directly. */
  kind?: ServiceIconKind
  size?: number
}

/** A small gold line drawing for a service. It takes the colour of the text around it. */
export default function ServiceIcon({ text = '', kind, size = 20 }: ServiceIconProps) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      style={{ flex: 'none' }}
    >
      {DRAWINGS[kind ?? iconKindFor(text)]}
    </svg>
  )
}
