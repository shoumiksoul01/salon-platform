import { commissionPlans } from '../mocks/adminPlans'
import type { CommissionPlan, PlanType } from '../mocks/adminPlans'
import { getMockMode, mockDelay } from './mock'

export type { CommissionPlan, PlanType } from '../mocks/adminPlans'

export interface PlanInput {
  name: string
  plan_type: PlanType
  commission_percent: number | null
  monthly_fee_poisha: number | null
}

const USE_MOCK = true

// In memory only, so a page reload brings the fixtures back.
let store: CommissionPlan[] = commissionPlans

export async function getPlans(): Promise<CommissionPlan[]> {
  if (!USE_MOCK) throw new Error('The plans API is not wired yet')

  return mockDelay<CommissionPlan[]>(() => {
    const mode = getMockMode()
    if (mode === 'error') throw new Error('Mock error')
    return mode === 'empty' ? [] : store
  })
}

// id is given when editing. The plan type of an existing plan never changes.
export async function savePlan(input: PlanInput, id?: string): Promise<CommissionPlan[]> {
  if (!USE_MOCK) throw new Error('The plans API is not wired yet')

  return mockDelay<CommissionPlan[]>(() => {
    const existing = id ? store.find((item) => item.id === id) : undefined
    if (id && !existing) throw new Error('not_found')

    const name = input.name.trim()
    if (!name) throw new Error('name_required')
    if (store.some((item) => item.id !== id && item.name.toLowerCase() === name.toLowerCase())) {
      throw new Error('name_taken')
    }

    const type = existing ? existing.plan_type : input.plan_type
    const percent = input.commission_percent
    const fee = input.monthly_fee_poisha
    if (type === 'commission' && (percent === null || percent < 0 || percent > 100)) {
      throw new Error('invalid_value')
    }
    if (type === 'subscription' && (fee === null || fee < 0 || !Number.isInteger(fee))) {
      throw new Error('invalid_value')
    }

    const values = {
      name,
      plan_type: type,
      commission_percent: type === 'commission' ? percent : null,
      monthly_fee_poisha: type === 'subscription' ? fee : null,
    }

    store = existing
      ? store.map((item) => (item.id === existing.id ? { ...item, ...values } : item))
      : [
          ...store,
          { id: crypto.randomUUID(), ...values, is_active: true, created_at: new Date().toISOString() },
        ]
    return store
  })
}

export async function setPlanActive(id: string, isActive: boolean): Promise<CommissionPlan[]> {
  if (!USE_MOCK) throw new Error('The plans API is not wired yet')

  return mockDelay<CommissionPlan[]>(() => {
    if (!store.some((item) => item.id === id)) throw new Error('not_found')
    store = store.map((item) => (item.id === id ? { ...item, is_active: isActive } : item))
    return store
  })
}