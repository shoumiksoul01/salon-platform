import type { BadgeVariant } from '../../components/ui'

// Shops for women get a soft rose badge; the others keep the plain grey one.
export function genderVariant(category: string): BadgeVariant {
  return category === 'women' ? 'rose' : 'neutral'
}
