// The question-and-answer path of the assistant: the list of topics and the keyword matcher.
// The answers are fixed texts in locales/<language>/assistant.json under qa.topics.<id>.
// Nothing here calls the server and nothing is generated: a typed question is only compared
// with the keyword lists below. English and Bengali words are always both checked, so a
// customer can type in either language whichever language the page is in.

export const FAQ_TOPICS = [
  'howToBook',
  'payment',
  'deposit',
  'cancel',
  'noShow',
  'queue',
  'confirmArrival',
  'reviews',
  'complaints',
  'notifications',
  'owners',
  'demo',
  'hours',
  'prices',
  'myBookings',
] as const
export type FaqTopic = (typeof FAQ_TOPICS)[number]

// Keywords per topic. A keyword that has Latin letters must match the start of a word
// ("cancel" also finds "cancelling"); a Bengali keyword may match anywhere in a word,
// because Bengali words take endings ("বুকিং" also finds "বুকিংয়ের").
// A short single English word (4 letters or fewer, such as "star" or "real") must be the whole
// word, so "star" does not find "start" and "real" does not find "really".
const KEYWORDS: Record<FaqTopic, string[]> = {
  howToBook: [
    'how to book', 'how do i book', 'how can i book', 'make a booking', 'book a', 'booking steps',
    'appointment', 'reserve', 'sign up', 'register', 'account', 'login', 'log in',
    'বুকিং করব', 'বুক করব', 'কীভাবে বুক', 'কিভাবে বুক', 'বুকিং কিভাবে', 'বুকিং কীভাবে',
    'অ্যাপয়েন্টমেন্ট', 'সিরিয়াল নিব', 'সিরিয়াল নেব', 'নিবন্ধন', 'অ্যাকাউন্ট', 'লগইন',
  ],
  payment: [
    'pay', 'payment', 'paying', 'bkash', 'nagad', 'card', 'cash', 'money', 'pay at shop', 'online payment',
    'পেমেন্ট', 'টাকা', 'বিকাশ', 'নগদ', 'কার্ড', 'দোকানে পরিশোধ', 'মূল্য পরিশোধ', 'পরিশোধ',
  ],
  deposit: [
    'deposit', 'advance', 'down payment', 'upfront', '30%', 'percent',
    'ডিপোজিট', 'অগ্রিম', 'অ্যাডভান্স', 'আগাম', 'শতাংশ',
  ],
  cancel: [
    'cancel', 'cancel my', 'cancel a booking', 'cancel the booking', 'cancellation', 'reschedule', 'reschedule my', 'change my booking', 'change the time', 'change time',
    'move my booking', 'refund', 'postpone', 'change my appointment',
    'বাতিল', 'ক্যানসেল', 'ক্যান্সেল', 'সময় বদল', 'সময় পরিবর্তন', 'রিশিডিউল', 'ফেরত', 'রিফান্ড',
  ],
  noShow: [
    'no show', 'no-show', 'noshow', 'miss', 'miss my', 'miss the', 'missed', 'did not come', "didn't come", 'did not show', 'not come',
    'না এলে', 'না আসলে', 'আসতে না পারলে', 'নো শো', 'নো-শো', 'অনুপস্থিত', 'হাজির না',
  ],
  queue: [
    'queue', 'line', 'waiting', 'wait time', 'wait', 'my turn', 'turn', 'check in', 'check-in', 'walk in', 'walk-in',
    'কিউ', 'লাইন', 'অপেক্ষা', 'পালা', 'চেক ইন', 'চেক-ইন', 'ওয়াক ইন',
  ],
  confirmArrival: [
    'are you coming', 'i am coming', 'confirm arrival', 'confirm my visit', 'confirm my booking', 'confirm',
    'confirmation', 'released', 'release',
    'আসছি', 'আসছেন', 'নিশ্চিত', 'কনফার্ম', 'কনফারমেশন', 'আসবেন কিনা',
  ],
  reviews: [
    'review', 'rating', 'rate', 'stars', 'star', 'feedback', 'comment', 'reply',
    'রিভিউ', 'রেটিং', 'মূল্যায়ন', 'তারকা', 'স্টার', 'মন্তব্য', 'মতামত', 'উত্তর',
  ],
  complaints: [
    'complaint', 'complain', 'problem with', 'report a problem', 'unhappy', 'bad service', 'issue',
    'অভিযোগ', 'সমস্যা', 'খারাপ সেবা', 'অসন্তুষ্ট',
  ],
  notifications: [
    'notification', 'notifications', 'notify', 'alert', 'email', 'sms', 'message', 'language', 'bangla',
    'bengali', 'english', 'translate', 'reminder',
    'নোটিফিকেশন', 'বিজ্ঞপ্তি', 'ইমেইল', 'ইমেল', 'এসএমএস', 'বার্তা', 'ভাষা', 'বাংলা', 'ইংরেজি', 'রিমাইন্ডার',
  ],
  owners: [
    'owner', 'list my', 'list your business', 'my shop', 'my salon', 'add my salon', 'add my shop', 'register my',
    'licence', 'license', 'trade licence', 'business', 'for shops', 'approve', 'approval',
    'মালিক', 'আমার দোকান', 'আমার সেলুন', 'আমার পার্লার', 'ব্যবসা', 'লাইসেন্স', 'ট্রেড লাইসেন্স', 'অনুমোদন', 'দোকান যুক্ত',
  ],
  hours: [
    'opening hours', 'opening time', 'open hours', 'working hours', 'closing time', 'open now', 'open on',
    'what time do you open', 'what time does it open', 'opens', 'close', 'timing', 'timings', 'hours',
    'খোলা', 'খোলার', 'কখন বন্ধ', 'বন্ধের সময়', 'সময়সূচি',
  ],
  prices: [
    'price', 'prices', 'pricing', 'cost', 'costs', 'charge', 'charges', 'how much does', 'how much is a',
    'how much for', 'cheapest', 'cheap',
    'দাম', 'মূল্য', 'খরচ', 'কত টাকা', 'সস্তা',
  ],
  myBookings: [
    'my bookings', 'where is my booking', 'where are my bookings', 'find my booking', 'see my booking',
    'view my booking', 'check my booking', 'booking history', 'past bookings', 'upcoming bookings',
    'booking list', 'my appointments',
    'বুকিং তালিকা', 'আগের বুকিং', 'আমার বুকিংগুলো', 'বুকিং কোথায়', 'বুকিং দেখব', 'বুকিং দেখতে', 'আসন্ন বুকিং',
  ],
  demo: [
    'demo', 'real', 'fake', 'test data', 'sample', 'simulated', 'simulation', 'sandbox', 'project', 'is this real',
    'ডেমো', 'আসল', 'নকল', 'সত্যি', 'নমুনা', 'প্রকল্প', 'প্রজেক্ট', 'পরীক্ষামূলক',
  ],
}

// Lower-case, and every character that is not a letter, a mark or a digit becomes a space.
// Marks (\p{M}) are kept because Bengali vowel signs are marks. "%" and "-" are kept
// inside keywords on purpose and turned into spaces on both sides, so "no-show" = "no show".
export function normalizeQuestion(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, ' ')
    .trim()
}

const HAS_LATIN = /[a-z]/

// A keyword that is only a number or only symbols (such as "30%") becomes just "30": ignore it
// unless it is a real word, so a typed "30" cannot pick a topic by accident.
const PREPARED: { topic: FaqTopic; word: string; latin: boolean; whole: boolean }[] = FAQ_TOPICS.flatMap((topic) =>
  KEYWORDS[topic]
    .map((raw) => normalizeQuestion(raw))
    .filter((word) => word.length >= 2 && !/^\p{N}+$/u.test(word))
    .map((word) => {
      const latin = HAS_LATIN.test(word)
      return { topic, word, latin, whole: latin && word.length <= 4 && !word.includes(' ') }
    }),
)

const MAX_QUESTION_LENGTH = 200

// When nothing matched: topics that have a keyword word starting like a typed word (the first
// four letters are the same, both words 5 letters or more). This catches typing mistakes such as
// "cancle" or "paymnet". Only used for "Did you mean", never as an answer.
// A typed word counts once for a topic. Little question words, and word starts that belong to
// three or more topics (such as "book"), say nothing about the topic and are skipped.
const SKIP_WORDS = new Set(['where', 'there', 'which', 'would', 'could', 'should', 'about', 'these', 'those', 'their', 'other'])

const TOPICS_BY_START = new Map<string, Set<FaqTopic>>()
for (const { topic, word, latin } of PREPARED) {
  if (!latin) continue
  for (const part of word.split(' ')) {
    if (part.length < 5) continue
    const start = part.slice(0, 4)
    TOPICS_BY_START.set(start, (TOPICS_BY_START.get(start) ?? new Set<FaqTopic>()).add(topic))
  }
}

export function nearTopics(question: string, max = 3): FaqTopic[] {
  const typed = normalizeQuestion(question.slice(0, MAX_QUESTION_LENGTH))
    .split(' ')
    .filter((word) => word.length >= 5 && HAS_LATIN.test(word) && !SKIP_WORDS.has(word))

  const hits = new Map<FaqTopic, number>()
  for (const word of typed) {
    const topics = TOPICS_BY_START.get(word.slice(0, 4))
    if (!topics || topics.size >= 3) continue
    for (const topic of topics) hits.set(topic, (hits.get(topic) ?? 0) + 1)
  }
  return FAQ_TOPICS.filter((topic) => hits.has(topic))
    .sort((a, b) => (hits.get(b) ?? 0) - (hits.get(a) ?? 0))
    .slice(0, max)
}

// The best topic for a typed question, or null when nothing fits well enough.
// Score = how many different keywords were found. The longest matched keyword text breaks a tie
// (a longer phrase is more specific); after that the order of FAQ_TOPICS decides, so the
// answer is always the same for the same words.
export function matchFaq(question: string): FaqTopic | null {
  const text = ` ${normalizeQuestion(question.slice(0, MAX_QUESTION_LENGTH))} `
  if (text.trim() === '') return null

  const score = new Map<FaqTopic, { count: number; length: number }>()
  for (const { topic, word, latin, whole } of PREPARED) {
    const found = whole ? text.includes(` ${word} `) : latin ? text.includes(` ${word}`) : text.includes(word)
    if (!found) continue
    const now = score.get(topic) ?? { count: 0, length: 0 }
    score.set(topic, { count: now.count + 1, length: now.length + word.length })
  }

  let best: FaqTopic | null = null
  let bestScore = { count: 0, length: 0 }
  for (const topic of FAQ_TOPICS) {
    const s = score.get(topic)
    if (!s) continue
    if (s.count > bestScore.count || (s.count === bestScore.count && s.length > bestScore.length)) {
      best = topic
      bestScore = s
    }
  }
  return best
}
