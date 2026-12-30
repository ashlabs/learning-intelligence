import { useState } from 'react'
import { buildDemoFeedback } from '../services/demoFeedback'
import type { FeedbackIssue, FeedbackPerspective } from '../services/demoFeedback'

const ISSUE_LABELS: Record<FeedbackIssue, string> = {
  none: 'No issue',
  navigation: 'Navigation or usability',
  question_availability: 'Verified question availability',
  response_time: 'Response time',
  curriculum_or_assignment: 'Curriculum or assignment workflow',
  access: 'Access or role management',
  other: 'Other',
}

function Rating({
  label, low, high, value, onChange,
}: {
  label: string; low: string; high: string; value: string; onChange: (value: string) => void
}) {
  return (
    <label className="school-field">{label}
      <select required value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Choose a rating</option>
        {[1, 2, 3, 4, 5].map((rating) => (
          <option key={rating} value={rating}>{rating}{rating === 1 ? ` — ${low}` : rating === 5 ? ` — ${high}` : ''}</option>
        ))}
      </select>
    </label>
  )
}

export function DemoFeedback({ perspective }: { perspective: FeedbackPerspective }) {
  const [ease, setEase] = useState('')
  const [usefulness, setUsefulness] = useState('')
  const [issue, setIssue] = useState<FeedbackIssue>('none')
  const [notice, setNotice] = useState('')

  function download() {
    try {
      const feedback = buildDemoFeedback(perspective, Number(ease), Number(usefulness), issue)
      const url = URL.createObjectURL(new Blob([JSON.stringify(feedback, null, 2)], { type: 'application/json' }))
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = 'learning-intelligence-demo-feedback.json'
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      setNotice('Download requested. Share the file with the demo facilitator only if you choose.')
    } catch {
      setNotice('Complete the feedback ratings before downloading.')
    }
  }

  return (
    <details className="curriculum-panel school-management-details">
      <summary>Demo feedback</summary>
      <p>Optional feedback for adult demo evaluators using synthetic profiles. Your responses are downloaded locally; nothing is submitted to the server.</p>
      <form onSubmit={(event) => { event.preventDefault(); download() }}>
        <p><strong>Perspective:</strong> {perspective === 'student' ? 'Learner' : perspective}</p>
        <Rating label="Ease of use" low="Very difficult" high="Very easy" value={ease} onChange={setEase} />
        <Rating label="Usefulness for learning or educational support" low="Not useful" high="Very useful"
          value={usefulness} onChange={setUsefulness} />
        <label className="school-field">Main issue encountered
          <select value={issue} onChange={(event) => setIssue(event.target.value as FeedbackIssue)}>
            {(Object.entries(ISSUE_LABELS) as [FeedbackIssue, string][]).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <button className="secondary-button" type="submit" disabled={!ease || !usefulness}>Download feedback</button>
      </form>
      {notice && <p role="status">{notice}</p>}
    </details>
  )
}
