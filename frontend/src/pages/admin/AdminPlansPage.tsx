import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  Badge,
  Button,
  EmptyState,
  FormField,
  Input,
  Modal,
  Skeleton,
  Table,
  useToast,
} from '../../components/ui'
import type { TableColumn } from '../../components/ui/Table'
import { getPlans, savePlan, setPlanActive } from '../../api/adminPlans'
import type { CommissionPlan, PlanType } from '../../api/adminPlans'
import { useAsync } from '../../hooks/useAsync'
import styles from './AdminPlansPage.module.css'

interface Editing {
  id: string | null
  type: PlanType
}

// Active plans first, then by name.
function byPriority(list: CommissionPlan[]): CommissionPlan[] {
  return [...list].sort(
    (a, b) => Number(b.is_active) - Number(a.is_active) || a.name.localeCompare(b.name),
  )
}

// ADM-04: commission and subscription plans (FR-10.3)
export default function AdminPlansPage() {
  const { t, i18n } = useTranslation('adminPlans')
  const toast = useToast()
  const { state, retry } = useAsync(getPlans)

  const [updated, setUpdated] = useState<CommissionPlan[] | null>(null)
  const [editing, setEditing] = useState<Editing | null>(null)
  const [name, setName] = useState('')
  const [value, setValue] = useState('')
  const [nameError, setNameError] = useState('')
  const [valueError, setValueError] = useState('')
  const [saving, setSaving] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)

  const locale = i18n.language.startsWith('bn') ? 'bn-BD' : 'en-GB'
  const numbers = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 })
  const money = new Intl.NumberFormat(locale, {
    style: 'currency',
    currency: 'BDT',
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  })

  const data = updated ?? (state.status === 'ready' ? state.data : null)
  const isCommission = editing?.type === 'commission'

  function openForm(type: PlanType, plan?: CommissionPlan) {
    setEditing({ id: plan?.id ?? null, type })
    setName(plan?.name ?? '')
    setValue(
      plan
        ? type === 'commission'
          ? String(plan.commission_percent ?? '')
          : String((plan.monthly_fee_poisha ?? 0) / 100)
        : '',
    )
    setNameError('')
    setValueError('')
  }

  async function submit() {
    if (!editing) return

    const trimmed = name.trim()
    const raw = value.trim().replace(',', '.')
    const number = Number(raw)
    const valueOk =
      raw !== '' &&
      Number.isFinite(number) &&
      number >= 0 &&
      (editing.type === 'subscription' || number <= 100)

    setNameError(trimmed ? '' : t('form.nameRequired'))
    setValueError(valueOk ? '' : t(isCommission ? 'form.percentInvalid' : 'form.feeInvalid'))
    if (!trimmed || !valueOk) return

    setSaving(true)
    try {
      setUpdated(
        await savePlan(
          {
            name: trimmed,
            plan_type: editing.type,
            commission_percent: isCommission ? Math.round(number * 100) / 100 : null,
            monthly_fee_poisha: isCommission ? null : Math.round(number * 100),
          },
          editing.id ?? undefined,
        ),
      )
      setEditing(null)
      toast.show({ message: t('saved'), variant: 'success' })
    } catch (error) {
      if (error instanceof Error && error.message === 'name_taken') {
        setNameError(t('form.nameTaken'))
      } else {
        toast.show({ message: t('failed'), variant: 'danger' })
      }
    } finally {
      setSaving(false)
    }
  }

  async function toggle(plan: CommissionPlan) {
    setBusyId(plan.id)
    try {
      setUpdated(await setPlanActive(plan.id, !plan.is_active))
      toast.show({ message: t('saved'), variant: 'success' })
    } catch {
      toast.show({ message: t('failed'), variant: 'danger' })
    } finally {
      setBusyId(null)
    }
  }

  const columns: TableColumn<CommissionPlan>[] = [
    {
      key: 'name',
      header: t('columns.name'),
      render: (row) => <span className={styles.name}>{row.name}</span>,
    },
    {
      key: 'type',
      header: t('columns.type'),
      render: (row) => (
        <Badge variant={row.plan_type === 'commission' ? 'info' : 'neutral'}>
          {t(`type.${row.plan_type}`)}
        </Badge>
      ),
    },
    {
      key: 'value',
      header: t('columns.value'),
      render: (row) =>
        row.plan_type === 'commission'
          ? t('value.percent', { value: numbers.format(row.commission_percent ?? 0) })
          : t('value.perMonth', { amount: money.format((row.monthly_fee_poisha ?? 0) / 100) }),
    },
    {
      key: 'status',
      header: t('columns.status'),
      render: (row) => (
        <Badge variant={row.is_active ? 'success' : 'neutral'}>
          {t(row.is_active ? 'status.active' : 'status.inactive')}
        </Badge>
      ),
    },
    {
      key: 'action',
      header: t('columns.action'),
      align: 'end',
      render: (row) => (
        <div className={styles.rowActions}>
          <Button
            type="button"
            variant="secondary"
            aria-label={t('actions.editItem', { name: row.name })}
            onClick={() => openForm(row.plan_type, row)}
          >
            {t('actions.edit')}
          </Button>
          <Button
            type="button"
            variant="secondary"
            disabled={busyId === row.id}
            aria-label={t(row.is_active ? 'actions.deactivateItem' : 'actions.activateItem', {
              name: row.name,
            })}
            onClick={() => void toggle(row)}
          >
            {t(row.is_active ? 'actions.deactivate' : 'actions.activate')}
          </Button>
        </div>
      ),
    },
  ]

  const modalTitle = editing
    ? editing.id
      ? t('modal.edit')
      : t(editing.type === 'commission' ? 'modal.newCommission' : 'modal.newSubscription')
    : ''

  return (
    <div className={styles.page}>
      <header>
        <h1>{t('title')}</h1>
        <p className={styles.intro}>{t('intro')}</p>
      </header>

      <div className={styles.toolbar}>
        <Button type="button" onClick={() => openForm('commission')}>
          {t('add.commission')}
        </Button>
        <Button type="button" variant="secondary" onClick={() => openForm('subscription')}>
          {t('add.subscription')}
        </Button>
      </div>

      {state.status === 'loading' && <Skeleton width="100%" height="16rem" />}

      {state.status === 'error' && (
        <div className={styles.error} role="alert">
          <EmptyState title={t('error.title')} description={t('error.hint')} />
          <Button type="button" onClick={retry}>
            {t('error.retry')}
          </Button>
        </div>
      )}

      {data &&
        (data.length > 0 ? (
          <Table
            columns={columns}
            rows={byPriority(data)}
            getRowKey={(row) => row.id}
            caption={t('title')}
          />
        ) : (
          <EmptyState title={t('empty.title')} description={t('empty.hint')} />
        ))}

      <Modal
        open={Boolean(editing)}
        onClose={() => setEditing(null)}
        title={modalTitle}
        closeLabel={t('common:actions.close')}
        footer={
          <div className={styles.actions}>
            <Button
              type="button"
              variant="secondary"
              disabled={saving}
              onClick={() => setEditing(null)}
            >
              {t('actions.cancel')}
            </Button>
            <Button type="button" disabled={saving} onClick={() => void submit()}>
              {t('actions.save')}
            </Button>
          </div>
        }
      >
        <FormField label={t('form.name')} error={nameError}>
          {(control) => (
            <Input
              {...control}
              value={name}
              maxLength={80}
              onChange={(event) => {
                setName(event.target.value)
                setNameError('')
              }}
            />
          )}
        </FormField>

        <FormField label={t(isCommission ? 'form.percent' : 'form.fee')} error={valueError}>
          {(control) => (
            <Input
              {...control}
              value={value}
              inputMode="decimal"
              maxLength={10}
              onChange={(event) => {
                setValue(event.target.value)
                setValueError('')
              }}
            />
          )}
        </FormField>
        <p className={styles.hint}>{t(isCommission ? 'form.percentHint' : 'form.feeHint')}</p>
      </Modal>
    </div>
  )
}