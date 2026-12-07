import { useCallback, useEffect, useState } from 'react'

// The whole state of the chat lives here, so it can be read in one go.
// It is kept in sessionStorage so a page change or a login does not lose it.
// Later parts add the answers of the guided search and the booking step to this state.

export type AssistantView = 'home' | 'find' | 'faq'

export interface AssistantState {
  view: AssistantView
}

export const STORAGE_KEY = 'assistant:v1'

const INITIAL: AssistantState = { view: 'home' }

function isView(value: unknown): value is AssistantView {
  return value === 'home' || value === 'find' || value === 'faq'
}

function load(): AssistantState {
  try {
    const saved: unknown = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null')
    if (saved && typeof saved === 'object' && 'view' in saved && isView(saved.view)) {
      return { view: saved.view }
    }
  } catch {
    // storage blocked or not valid JSON: start fresh
  }
  return INITIAL
}

export function useAssistant() {
  const [state, setState] = useState<AssistantState>(load)

  useEffect(() => {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state))
    } catch {
      // storage can be blocked; the chat still works for this visit
    }
  }, [state])

  const go = useCallback((view: AssistantView) => setState({ view }), [])
  const restart = useCallback(() => setState(INITIAL), [])

  return { state, go, restart }
}
