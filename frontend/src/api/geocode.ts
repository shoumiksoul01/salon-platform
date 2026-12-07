export interface PlaceGuess {
  address: string
  area: string
}

// Asks OpenStreetMap (Nominatim) what is at a map point. Returns null if nothing is found.
export async function reverseGeocode(lat: number, lng: number, lang: string): Promise<PlaceGuess | null> {
  const url =
    'https://nominatim.openstreetmap.org/reverse?format=jsonv2&addressdetails=1&zoom=18' +
    `&lat=${lat}&lon=${lng}&accept-language=${lang}`
  const response = await fetch(url)
  if (!response.ok) return null
  const data = (await response.json()) as {
    display_name?: string
    address?: Record<string, string>
  }
  const a = data.address ?? {}
  const street = [a.house_number, a.road].filter(Boolean).join(' ')
  const area = a.suburb || a.neighbourhood || a.quarter || a.village || a.city_district || a.town || a.city || ''
  const parts = [street, a.neighbourhood && a.neighbourhood !== area ? a.neighbourhood : '', area, a.city || a.town || '']
    .filter((part, index, all) => part && all.indexOf(part) === index)
  const address = parts.join(', ') || data.display_name || ''
  if (!address) return null
  return { address, area }
}
