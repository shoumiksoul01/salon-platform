// Is the assistant shown? Three switches, in this order:
//   VITE_ASSISTANT=off  -> never shown (the kill switch, set in Cloudflare, then build again)
//   VITE_ASSISTANT=on   -> shown
//   not set             -> shown when ASSISTANT_PUBLIC is true, or while developing locally
//
// ASSISTANT_PUBLIC stays false while the assistant is being built, so a half-finished chat is
// never shown on the live site. The last part of the work (docs) sets it to true.
const ASSISTANT_PUBLIC = false

export function isAssistantEnabled(): boolean {
  const setting = import.meta.env.VITE_ASSISTANT
  if (setting === 'off') return false
  if (setting === 'on') return true
  return ASSISTANT_PUBLIC || import.meta.env.DEV
}
