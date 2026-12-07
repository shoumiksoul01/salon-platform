// Is the assistant shown? Three switches, in this order:
//   VITE_ASSISTANT=off  -> never shown (the kill switch, set in Cloudflare, then build again)
//   VITE_ASSISTANT=on   -> shown
//   not set             -> shown when ASSISTANT_PUBLIC is true, or while developing locally
//
// ASSISTANT_PUBLIC was false while the assistant was being built, so a half-finished chat was
// never shown on the live site. It is true now that the find, booking and question paths are done.
const ASSISTANT_PUBLIC = true

// The home page dispatches this on `window` to open the chat panel.
export const ASSISTANT_OPEN_EVENT = 'assistant:open'

export function isAssistantEnabled(): boolean {
  const setting = import.meta.env.VITE_ASSISTANT
  if (setting === 'off') return false
  if (setting === 'on') return true
  return ASSISTANT_PUBLIC || import.meta.env.DEV
}
