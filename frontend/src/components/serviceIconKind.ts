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
