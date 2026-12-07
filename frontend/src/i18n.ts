import i18n from 'i18next'
import type { PostProcessorModule, Resource } from 'i18next'
import { initReactI18next } from 'react-i18next'

export const SUPPORTED_LANGUAGES = ['en', 'bn'] as const
export type Language = (typeof SUPPORTED_LANGUAGES)[number]

const STORAGE_KEY = 'salon.language'

// Loads every frontend/src/locales/<language>/<area>.json automatically.
// A new area file (public, auth, booking, ...) needs no change in this file.
const modules = import.meta.glob<Record<string, unknown>>('./locales/*/*.json', {
  eager: true,
  import: 'default',
})

const resources: Resource = {}
for (const [path, content] of Object.entries(modules)) {
  const match = path.match(/\.\/locales\/([^/]+)\/([^/]+)\.json$/)
  if (!match) continue
  const [, language, area] = match
  const bucket = (resources[language] ??= {})
  bucket[area] = content
}

function isLanguage(value: string | null): value is Language {
  return value === 'en' || value === 'bn'
}

// A saved choice wins. Otherwise use the browser language: Bengali if it
// starts with "bn", English for everything else.
function getInitialLanguage(): Language {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (isLanguage(saved)) return saved
  } catch {
    // storage can be blocked, fall through to the browser language
  }
  return navigator.language.toLowerCase().startsWith('bn') ? 'bn' : 'en'
}

// In Bengali, the numbers inside translated text (minutes, counts, prices) use Bangla digits:
// 90 becomes ৯০. Dates and money that go through Intl with "bn-BD" already do this.
// Keys that show an example the person has to type (a phone number, "800 or 799.50") keep
// their digits, because the form only accepts 0-9.
const BANGLA_DIGITS = ['০', '১', '২', '৩', '৪', '৫', '৬', '৭', '৮', '৯']
const KEEP_DIGITS_KEY = /(Hint|Invalid|Placeholder)$/

const banglaDigits: PostProcessorModule = {
  type: 'postProcessor',
  name: 'banglaDigits',
  process(value, key, options, translator) {
    const language =
      (options as { lng?: string } | undefined)?.lng ?? (translator as { language?: string })?.language
    const lastKey = Array.isArray(key) ? key[key.length - 1] : key
    if (typeof value !== 'string' || !language?.startsWith('bn')) return value
    if (KEEP_DIGITS_KEY.test(String(lastKey))) return value
    return value.replace(/[0-9]/g, (digit) => BANGLA_DIGITS[Number(digit)])
  },
}

// Call this from the language switcher. It also remembers the choice.
export function setLanguage(language: Language) {
  try {
    localStorage.setItem(STORAGE_KEY, language)
  } catch {
    // storage can be blocked, the language still changes for this session
  }
  void i18n.changeLanguage(language)
}

// Keeps <html lang> in sync (the tokens use :lang(bn) for Bengali line height)
i18n.on('languageChanged', (language) => {
  document.documentElement.lang = language
})

void i18n.use(banglaDigits).use(initReactI18next).init({
  resources,
  lng: getInitialLanguage(),
  fallbackLng: 'en',
  defaultNS: 'common',
  ns: Object.keys(resources.en ?? {}),
  interpolation: { escapeValue: false },
  postProcess: ['banglaDigits'],
})

export default i18n