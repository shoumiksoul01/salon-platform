// Commission and subscription plans (FR-10.3). Shaped like the commission_plans table in docs/schema.sql.
export type PlanType = 'commission' | 'subscription'

export interface CommissionPlan {
  id: string
  name: string
  plan_type: PlanType
  commission_percent: number | null
  monthly_fee_poisha: number | null
  is_active: boolean
  created_at: string
}

export const commissionPlans: CommissionPlan[] = [
  {
    id: '5b0c1a52-6f55-4f0e-9a41-0d1a7f3c2e01',
    name: 'Standard commission',
    plan_type: 'commission',
    commission_percent: 10,
    monthly_fee_poisha: null,
    is_active: true,
    created_at: '2026-09-01T06:00:00.000Z',
  },
  {
    id: '5b0c1a52-6f55-4f0e-9a41-0d1a7f3c2e02',
    name: 'Launch offer',
    plan_type: 'commission',
    commission_percent: 5,
    monthly_fee_poisha: null,
    is_active: true,
    created_at: '2026-09-01T06:05:00.000Z',
  },
  {
    id: '5b0c1a52-6f55-4f0e-9a41-0d1a7f3c2e03',
    name: 'Silver monthly',
    plan_type: 'subscription',
    commission_percent: null,
    monthly_fee_poisha: 99900,
    is_active: true,
    created_at: '2026-09-02T06:00:00.000Z',
  },
  {
    id: '5b0c1a52-6f55-4f0e-9a41-0d1a7f3c2e04',
    name: 'Gold monthly',
    plan_type: 'subscription',
    commission_percent: null,
    monthly_fee_poisha: 199900,
    is_active: true,
    created_at: '2026-09-02T06:05:00.000Z',
  },
  {
    id: '5b0c1a52-6f55-4f0e-9a41-0d1a7f3c2e05',
    name: 'Old flat rate',
    plan_type: 'commission',
    commission_percent: 15,
    monthly_fee_poisha: null,
    is_active: false,
    created_at: '2026-08-15T06:00:00.000Z',
  },
]