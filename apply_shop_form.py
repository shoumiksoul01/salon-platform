"""Run from the repo root:  python apply_shop_form.py
1. Fixes the gender dropdown labels (shop.gender.men / shop.gender.women).
2. When the owner clicks the map, drags the pin, or presses "Use my location",
   the Address and Area boxes are filled in automatically (OpenStreetMap lookup).
"""
import json, pathlib, sys

root = pathlib.Path('frontend/src')
if not root.exists():
    sys.exit('Run this from the salon-platform folder (the one that contains frontend/).')

# ---- 1. locale keys -------------------------------------------------------
NEW = {
    'en': {'men': 'Men', 'women': 'Women', 'gents': 'Men', 'ladies': 'Women',
           'lookingUp': 'Finding the address for this pin...',
           'addressFilled': 'Address filled from the map. You can edit it.',
           'addressLookupFailed': 'Could not find the address. Please type it.'},
    'bn': {'men': 'পুরুষ', 'women': 'মহিলা', 'gents': 'পুরুষ', 'ladies': 'মহিলা',
           'lookingUp': 'এই পিনের ঠিকানা খোঁজা হচ্ছে...',
           'addressFilled': 'মানচিত্র থেকে ঠিকানা বসানো হয়েছে। চাইলে বদলাতে পারেন।',
           'addressLookupFailed': 'ঠিকানা পাওয়া যায়নি। অনুগ্রহ করে লিখুন।'},
}
for lang, add in NEW.items():
    p = root / 'locales' / lang / 'owner.json'
    raw = p.read_bytes().decode('utf-8')
    nl = '\r\n' if '\r\n' in raw else '\n'
    data = json.loads(raw)
    shop = data['shop']
    shop.setdefault('gender', {})
    for k in ('men', 'women', 'gents', 'ladies'):
        shop['gender'].setdefault(k, add[k])
    for k in ('lookingUp', 'addressFilled', 'addressLookupFailed'):
        shop.setdefault(k, add[k])
    out = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    p.write_bytes(out.replace('\n', nl).encode('utf-8'))
    print('updated', p)

# ---- 2. reverse geocoding helper -----------------------------------------
(root / 'api' / 'geocode.ts').write_text('''export interface PlaceGuess {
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
''', encoding='utf-8')
print('created api/geocode.ts')

# ---- 3. wire it into the page --------------------------------------------
page = root / 'pages' / 'owner' / 'ShopSetupPage.tsx'
src = page.read_bytes().decode('utf-8')
nl = '\r\n' if '\r\n' in src else '\n'
s = src.replace('\r\n', '\n')

def sub(old, new):
    global s
    if old not in s:
        sys.exit('Could not find this piece in ShopSetupPage.tsx (file differs from what I expected):\n' + old)
    s = s.replace(old, new, 1)

sub("import MapPicker from '../../components/MapPicker'",
    "import { reverseGeocode } from '../../api/geocode'\nimport MapPicker from '../../components/MapPicker'")

sub("  function locateMe() {",
"""  async function fillAddressFrom(next: MapPoint) {
    try {
      const guess = await reverseGeocode(next.lat, next.lng, i18n.language === 'bn' ? 'bn' : 'en')
      if (!guess) {
        toast.show({ message: t('shop.addressLookupFailed'), variant: 'warning' })
        return
      }
      setAddress(guess.address)
      if (guess.area) setArea(guess.area)
      setErrors((previous) => ({ ...previous, address: undefined }))
      toast.show({ message: t('shop.addressFilled'), variant: 'success' })
    } catch {
      toast.show({ message: t('shop.addressLookupFailed'), variant: 'warning' })
    }
  }

  function choosePoint(next: MapPoint) {
    setPoint(next)
    void fillAddressFrom(next)
  }

  function locateMe() {""")

sub("        setPoint({ lat: position.coords.latitude, lng: position.coords.longitude })\n        setFocusKey((key) => key + 1)",
    "        choosePoint({ lat: position.coords.latitude, lng: position.coords.longitude })\n        setFocusKey((key) => key + 1)")

sub("                  onChange={setPoint}", "                  onChange={choosePoint}")

page.write_bytes(s.replace('\n', nl).encode('utf-8'))
print('updated ShopSetupPage.tsx')
print('Done. Restart Vite and test /owner/shop.')
