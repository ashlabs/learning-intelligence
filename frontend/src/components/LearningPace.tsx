import { useState } from 'react'
import { loadLearningPace } from '../services/api'
import type { LearningPacePrediction } from '../services/api'

const reasonMessages: Record<string, string> = {
  no_evidence: 'No recorded evidence yet.',
  no_eligible_evidence: 'No eligible independent practice yet.',
  insufficient_eligible_opportunities:
    'Insufficient eligible practice history.',
  criterion_already_attained: 'Skill criterion already attained.',
  latest_evidence_ineligible:
    'Latest response is not eligible for prediction.',
  unsupported_skill: 'Predictive modeling does not cover this skill.',
  inference_unavailable: 'Prediction service temporarily unavailable.',
  state_inconsistent: 'Skill progress could not be verified.',
}

interface Props {
  learnerId: string
  skillCode: string
  stateRevision: number | null
}

export function LearningPace({
  learnerId,
  skillCode,
  stateRevision,
}: Props) {
  const [prediction, setPrediction] =
    useState<LearningPacePrediction | null>(null)

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function fetchPrediction() {
    setLoading(true)
    setError(null)
    setPrediction(null)

    try {
      const result = await loadLearningPace(learnerId, skillCode)

      if (result.skill_code !== skillCode) {
        throw new Error('Unexpected prediction response.')
      }

      if (
        result.status !== 'unavailable' &&
        result.state_revision !== stateRevision
      ) {
        throw new Error('Learner progress has changed. Refresh the page.')
      }

      setPrediction(result)
    } catch (error) {
      setError(
        error instanceof Error
          ? error.message
          : 'Learning pace unavailable.',
      )
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="learning-pace">
      <button
        className="text-button"
        type="button"
        disabled={loading}
        onClick={fetchPrediction}
      >
        {loading
          ? 'Retrieving estimate…'
          : prediction
            ? 'Refresh learning pace'
            : 'View learning pace'}
      </button>

      {error && <p role="alert">{error}</p>}

      {prediction?.status === 'available' &&
        prediction.probabilities && (
          <div className="pace-result">
            <strong>Probability of attaining skill criterion</strong>

            {[3, 5].map((horizon) => {
              const probability =
                horizon === 3
                  ? prediction.probabilities!.within_3
                  : prediction.probabilities!.within_5

              return (
                <div className="pace-estimate" key={horizon}>
                  <span>
                    Within {horizon} eligible practice opportunities
                  </span>
                  <strong>{Math.round(probability * 100)}%</strong>
                  <progress
                    max={1}
                    value={probability}
                    aria-label={`Probability within ${horizon} opportunities`}
                  />
                </div>
              )
            })}

            <p className="progress-note">
              Model estimate, not guaranteed mastery or elapsed time.
              Not yet validated with live platform learners.
            </p>

            <small>{prediction.model_version}</small>
          </div>
        )}

      {prediction && prediction.status !== 'available' && (
        <p className="progress-note">
          {reasonMessages[prediction.reason ?? ''] ??
            'Learning pace estimate unavailable.'}
        </p>
      )}
    </div>
  )
}