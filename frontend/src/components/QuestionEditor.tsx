import { useState } from 'react'
import type { FormEvent } from 'react'
import { saveAssessmentItem } from '../services/assessment'
import type {
  AssessmentItem,
  AuthoringCurriculum,
  QuestionType,
} from '../services/assessment'

const formats = ['fraction', 'decimal', 'percent']
const units = [
  'mm', 'cm', 'm', 'km', 'in', 'ft', 'yd', 'mi',
  'mg', 'g', 'kg', 'mL', 'L', 's', 'min', 'h',
]

interface Field {
  name: string
  label: string
  options?: string[]
  initial?: string
}

function problemSpecification(skillCode: string): {
  type: string
  fields: Field[]
} {
  switch (skillCode) {
    case 'MATH-001':
      return {
        type: 'representation_conversion',
        fields: [
          { name: 'value', label: 'Value to convert' },
          {
            name: 'source_format',
            label: 'From format',
            options: formats,
          },
          {
            name: 'target_format',
            label: 'To format',
            options: formats,
            initial: 'percent',
          },
        ],
      }

    case 'MATH-002':
      return {
        type: 'linear_equation',
        fields: [
          { name: 'a', label: 'Coefficient a' },
          { name: 'b', label: 'Constant b' },
          { name: 'c', label: 'Right-hand side c' },
        ],
      }

    case 'MATH-008':
      return {
        type: 'unit_conversion',
        fields: [
          { name: 'value', label: 'Value to convert' },
          {
            name: 'source_unit',
            label: 'From unit',
            options: units,
            initial: 'm',
          },
          {
            name: 'target_unit',
            label: 'To unit',
            options: units,
            initial: 'cm',
          },
        ],
      }

    default:
      return {
        type: 'arithmetic',
        fields: [
          { name: 'expression', label: 'Mathematical expression' },
        ],
      }
  }
}

export default function QuestionEditor({
  published,
  item,
  onSaved,
  onCancel,
}: {
  published: AuthoringCurriculum
  item: AssessmentItem | null
  onSaved: () => void
  onCancel: () => void
}) {
  const targets = published.skill_mappings.objectives.flatMap(
    (objective) =>
      objective.mappings
        .filter(
          (mapping) =>
            objective.resolution_status === 'mapped' &&
            mapping.review_status === 'approved' &&
            mapping.skill_status === 'active' &&
            ['direct', 'partial'].includes(mapping.alignment_type) &&
            /^MATH-00[1-8]$/.test(mapping.skill_code),
        )
        .map((mapping) => ({
          ...mapping,
          objectiveId: objective.objective_id,
          title: objective.title,
          key: `${objective.objective_id}:${mapping.skill_id}`,
        })),
  )

  const [targetKey, setTargetKey] = useState(
    item
      ? `${item.objective_id}:${item.skill_id}`
      : targets[0]?.key ?? '',
  )
  const [questionType, setQuestionType] = useState<QuestionType>(
    item?.question_type ?? 'numeric',
  )
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const target = targets.find((entry) => entry.key === targetKey)
  const answer = item?.answer_specification

  const choiceIds = answer?.choices?.length
    ? answer.choices.map((choice) => choice.choice_id)
    : ['A', 'B', 'C', 'D']

  if (!target) {
    return (
      <div className="question-card">
        <p>No eligible canonical skill mapping is available.</p>
        <button className="text-button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    )
  }

  const specification = problemSpecification(target.skill_code)

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!target || busy) return

    const data = new FormData(event.currentTarget)
    const get = (name: string) => String(data.get(name) ?? '').trim()

    const problem = {
      problem_type: specification.type,
      ...Object.fromEntries(
        specification.fields.map((field) => [field.name, get(field.name)]),
      ),
    }

    const unit =
      specification.type === 'unit_conversion'
        ? get('target_unit')
        : null

    const multipleChoice = questionType === 'multiple_choice'

    setBusy(true)
    setError('')

    try {
      await saveAssessmentItem(
        {
          curriculum_id: published.curriculum.curriculum_id,
          curriculum_revision: published.curriculum.draft_revision,
          objective_id: target.objectiveId,
          skill_id: target.skill_id,
          difficulty: get('difficulty') as AssessmentItem['difficulty'],
          source_references: item?.source_references ?? [],
          candidate: {
            question_type: questionType,
            problem,
            rules: {
              required_format: get('required_format') || null,
              rounding_places: get('rounding_places')
                ? Number(get('rounding_places'))
                : null,
              require_simplified_fraction:
                data.has('require_simplified_fraction'),
              allow_expression:
                questionType === 'mathematical_expression',
            },
            proposed_answer: multipleChoice
              ? null
              : { value: get('answer'), unit },
            choices: multipleChoice
              ? choiceIds.map((id) => ({
                  choice_id: id,
                  response: { value: get(`choice_${id}`), unit },
                }))
              : [],
            proposed_correct_choice_id: multipleChoice
              ? get('correct_choice')
              : null,
          },
        },
        item?.item_id,
      )

      onSaved()
    } catch (reason: unknown) {
      setError(
        reason instanceof Error
          ? reason.message
          : 'Unable to save question',
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="question-card question-editor" onSubmit={save}>
      <h2>{item ? 'Edit question' : 'Create question'}</h2>

      <label>
        Learning objective and skill
        <select
          value={targetKey}
          disabled={item !== null || busy}
          onChange={(event) => setTargetKey(event.target.value)}
        >
          {targets.map((entry) => (
            <option key={entry.key} value={entry.key}>
              {entry.title} · {entry.skill_code}
              {' · '}{entry.alignment_type}
            </option>
          ))}
        </select>
      </label>

      <label>
        Difficulty
        <select name="difficulty" defaultValue={item?.difficulty ?? 'foundational'}>
          <option value="foundational">Foundational</option>
          <option value="standard">Standard</option>
          <option value="advanced">Advanced</option>
        </select>
      </label>

      <label>
        Response type
        <select
          value={questionType}
          onChange={(event) =>
            setQuestionType(event.target.value as QuestionType)
          }
        >
          <option value="numeric">Numerical answer</option>
          <option value="mathematical_expression">
            Mathematical expression
          </option>
          <option value="multiple_choice">Multiple choice</option>
        </select>
      </label>

      <div className="question-editor" key={targetKey}>
        {specification.type === 'linear_equation' && (
          <p>Equation format: ax + b = c</p>
        )}

        {specification.fields.map((field) => {
          const initial =
            item?.verification_specification[field.name] ??
            field.initial ??
            ''

          return (
            <label key={field.name}>
              {field.label}

              {field.options ? (
                <select
                  name={field.name}
                  defaultValue={initial || field.options[0]}
                >
                  {field.options.map((option) => (
                    <option key={option} value={option}>{option}</option>
                  ))}
                </select>
              ) : (
                <input
                  name={field.name}
                  defaultValue={initial}
                  maxLength={256}
                  required
                />
              )}
            </label>
          )
        })}
      </div>

      {questionType === 'multiple_choice' ? (
        <>
          {choiceIds.map((id) => (
            <label key={id}>
              Option {id}
              <input
                name={`choice_${id}`}
                defaultValue={
                  answer?.choices?.find(
                    (choice) => choice.choice_id === id,
                  )?.response.value ?? ''
                }
                required
                maxLength={256}
              />
            </label>
          ))}

          <label>
            Proposed correct option
            <select
              name="correct_choice"
              defaultValue={answer?.proposed_correct_choice_id ?? choiceIds[0]}
            >
              {choiceIds.map((id) => (
                <option key={id} value={id}>{id}</option>
              ))}
            </select>
          </label>
        </>
      ) : (
        <label>
          Proposed correct answer
          <input
            name="answer"
            defaultValue={answer?.proposed_answer?.value ?? ''}
            required
            maxLength={256}
          />
        </label>
      )}

      <details>
        <summary>Answer requirements</summary>

        <div className="question-editor">
          <label>
            Required format
            <select
              name="required_format"
              defaultValue={answer?.rules?.required_format ?? ''}
            >
              <option value="">Automatic</option>
              {['integer', ...formats].map((format) => (
                <option key={format} value={format}>{format}</option>
              ))}
            </select>
          </label>

          <label>
            Decimal places (optional)
            <input
              type="number"
              name="rounding_places"
              min="0"
              max="6"
              defaultValue={answer?.rules?.rounding_places ?? ''}
            />
          </label>

          <label className="checkbox-label">
            <input
              type="checkbox"
              name="require_simplified_fraction"
              defaultChecked={answer?.rules?.require_simplified_fraction}
            />
            Require simplified fraction
          </label>
        </div>
      </details>

      {error && (
        <p className="error-message" role="alert">{error}</p>
      )}

      <div className="question-actions">
        <button type="submit" className="primary-button" disabled={busy}>
          {busy ? 'Saving…' : 'Save draft'}
        </button>

        <button
          type="button"
          className="secondary-button"
          disabled={busy}
          onClick={onCancel}
        >
          Cancel
        </button>
      </div>
    </form>
  )
}