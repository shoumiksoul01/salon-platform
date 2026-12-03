import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Button, FormField, Modal, Select, useToast } from './ui'
import { COMPLAINT_MAX, fileComplaint } from '../api/bookings'
import type { ComplaintType, MyBooking } from '../api/bookings'
import styles from './BookingDialogs.module.css'

// File a complaint about a booking (FR-10.2). Open it by passing a booking; pass null to close it.
// The admin reads it on the moderation page. Nothing about the booking changes, so there is no
// updated booking to hand back: `onDone` only says that the complaint was sent.
interface DialogProps {
  booking: MyBooking | null
  onClose: () => void
  onDone: () => void
}

const TYPES: ComplaintType[] = ['dispute', 'refund']

function Form({ booking, onClose, onDone }: { booking: MyBooking; onClose: () => void; onDone: () => void }) {
  const { t, i18n } = useTranslation(['customer', 'common'])
  const toast = useToast()
  const number = new Intl.NumberFormat(i18n.language.startsWith('bn') ? 'bn-BD' : 'en-GB')
  const [type, setType] = useState<ComplaintType>('dispute')
  const [text, setText] = useState('')
  const [error, setError] = useState<string | undefined>()
  const [busy, setBusy] = useState(false)

  async function handleSubmit() {
    const trimmed = text.trim()
    if (trimmed.length === 0) {
      setError(t('bookings.dialogs.complaint.required'))
      return
    }
    if (trimmed.length > COMPLAINT_MAX) {
      setError(t('bookings.dialogs.complaint.tooLong', { max: number.format(COMPLAINT_MAX) }))
      return
    }
    setBusy(true)
    try {
      await fileComplaint(booking.id, type, trimmed)
      toast.show({ message: t('bookings.dialogs.complaint.done'), variant: 'success' })
      onDone()
    } catch {
      toast.show({ message: t('bookings.dialogs.failed'), variant: 'danger' })
      setBusy(false)
    }
  }

  return (
    <>
      <p className={styles.lead}>{booking.shop_name}</p>
      <p className={styles.line}>{booking.service_names.join(', ')}</p>

      <div className={styles.stack}>
        <FormField label={t('bookings.dialogs.complaint.typeLabel')}>
          {(control) => (
            <Select {...control} value={type} onChange={(event) => setType(event.target.value as ComplaintType)}>
              {TYPES.map((value) => (
                <option key={value} value={value}>
                  {t(`bookings.dialogs.complaint.types.${value}`)}
                </option>
              ))}
            </Select>
          )}
        </FormField>

        <FormField
          label={t('bookings.dialogs.complaint.descriptionLabel')}
          hint={t('bookings.dialogs.complaint.descriptionHint', { max: number.format(COMPLAINT_MAX) })}
          error={error}
          required
        >
          {(control) => (
            <textarea
              id={control.id}
              aria-describedby={control['aria-describedby']}
              aria-invalid={control.invalid || undefined}
              required={control.required}
              className={styles.textarea}
              rows={5}
              value={text}
              onChange={(event) => {
                setText(event.target.value)
                setError(undefined)
              }}
            />
          )}
        </FormField>
      </div>

      <div className={styles.actions}>
        <Button variant="secondary" onClick={onClose} disabled={busy}>
          {t('common:actions.cancel')}
        </Button>
        <Button onClick={handleSubmit} loading={busy}>
          {t('bookings.dialogs.complaint.submit')}
        </Button>
      </div>
    </>
  )
}

export default function ComplaintDialog({ booking, onClose, onDone }: DialogProps) {
  const { t } = useTranslation(['customer', 'common'])
  return (
    <Modal
      open={booking !== null}
      onClose={onClose}
      title={t('bookings.dialogs.complaint.title')}
      closeLabel={t('common:actions.close')}
    >
      {booking && <Form booking={booking} onClose={onClose} onDone={onDone} />}
    </Modal>
  )
}
