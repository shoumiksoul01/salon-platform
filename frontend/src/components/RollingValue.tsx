import styles from './RollingValue.module.css'

// A new value rolls up into place. The key restarts the animation on every change.
export default function RollingValue({ value }: { value: string }) {
  return (
    <span className={styles.window}>
      <span key={value} className={styles.value}>
        {value}
      </span>
    </span>
  )
}
