import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Button, Input } from '../ui'
import { FAQ_TOPICS, matchFaq, nearTopics } from './faq'
import type { FaqTopic } from './faq'
import MessageBubble from './MessageBubble'
import { scrollToAnchor } from './scroll'
import styles from './FaqFlow.module.css'

// FAQ answers are verified, fixed locale text. This flow does not call the server.
interface FaqFlowProps {
  onNavigate: () => void // closes the chat when a link is opened
}

export default function FaqFlow({ onNavigate }: FaqFlowProps) {
  const { t } = useTranslation('assistant')
  const [question, setQuestion] = useState('')
  const [lastQuestion, setLastQuestion] = useState('')
  const [activeTopic, setActiveTopic] = useState<FaqTopic | null>(null)
  const [noMatch, setNoMatch] = useState(false)
  const [near, setNear] = useState<FaqTopic[]>([])
  const anchorRef = useRef<HTMLDivElement>(null)

  // A new question and its answer scroll into view.
  useEffect(() => {
    if (lastQuestion) scrollToAnchor(anchorRef.current)
  }, [lastQuestion, activeTopic, noMatch])

  function chooseTopic(topic: FaqTopic) {
    setLastQuestion(t(`qa.topics.${topic}.q`))
    setActiveTopic(topic)
    setNoMatch(false)
    setNear([])
    setQuestion('')
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = question.trim()
    if (!value) return
    const topic = matchFaq(value)
    setLastQuestion(value)
    setActiveTopic(topic)
    setNoMatch(topic === null)
    setNear(topic === null ? nearTopics(value) : [])
    setQuestion('')
  }

  return (
    <section className={styles.root} aria-label={t('faq')}>
      <MessageBubble>{t('qa.intro')}</MessageBubble>

      <div ref={anchorRef} className={styles.anchor} aria-hidden="true" />
      {lastQuestion && <MessageBubble from="user">{lastQuestion}</MessageBubble>}
      {activeTopic && <MessageBubble>{t(`qa.topics.${activeTopic}.a`)}</MessageBubble>}
      {noMatch && <MessageBubble>{t('qa.noMatch')}</MessageBubble>}
      {noMatch && near.length > 0 && (
        <>
          <MessageBubble>{t('qa.didYouMean')}</MessageBubble>
          <div className={styles.chips}>
            {near.map((topic) => (
              <Button key={topic} variant="secondary" className={styles.chip} onClick={() => chooseTopic(topic)}>
                {t(`qa.topics.${topic}.q`)}
              </Button>
            ))}
          </div>
        </>
      )}
      {noMatch && (
        <Link className={styles.link} to="/about" onClick={onNavigate}>
          {t('qa.about')}
        </Link>
      )}
      {(activeTopic || noMatch) && <MessageBubble>{t('qa.more')}</MessageBubble>}

      <div className={styles.chips}>
        {FAQ_TOPICS.map((topic) => (
          <Button
            key={topic}
            variant="secondary"
            className={styles.chip}
            aria-pressed={activeTopic === topic}
            onClick={() => chooseTopic(topic)}
          >
            {t(`qa.topics.${topic}.q`)}
          </Button>
        ))}
      </div>

      <form className={styles.form} onSubmit={submit}>
        <Input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder={t('qa.placeholder')}
          aria-label={t('qa.placeholder')}
          maxLength={200}
        />
        <Button type="submit" disabled={!question.trim()}>
          {t('qa.ask')}
        </Button>
      </form>
    </section>
  )
}
