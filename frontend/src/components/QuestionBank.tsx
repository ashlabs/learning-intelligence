import { useWorkspaceNavigation } from '../services/workspaceNavigation'
import { useEffect, useState } from 'react'
import {
    loadAssessmentItems,
    loadOwnedCurricula,
    loadPublishedCurriculum,
} from '../services/assessment'
import type {
    AssessmentItemPage,
    OwnedCurriculum,
} from '../services/assessment'
import QuestionEditor from './QuestionEditor'

import {
    verifyAssessmentItem,
    retireAssessmentItem,
} from '../services/assessment'

import type {
    AssessmentItem,
    AuthoringCurriculum,
} from '../services/assessment'

function CurriculumQuestions({
    curriculum,
}: {
    curriculum: OwnedCurriculum
}) {
    const [page, setPage] = useState<AssessmentItemPage | null>(null)
    const [titles, setTitles] = useState<Record<string, string>>({})
    const [offset, setOffset] = useState(0)
    const [error, setError] = useState('')
    const [published, setPublished] = useState<AuthoringCurriculum | null>(null)
    const [editor, setEditor] = useState<{ item: AssessmentItem | null } | null>(null)
    const [reload, setReload] = useState(0)
    const [busy, setBusy] = useState(false)

    useEffect(() => {
        let cancelled = false

        Promise.all([
            loadPublishedCurriculum(curriculum.curriculum_id),
            loadAssessmentItems(
                curriculum.curriculum_id,
                curriculum.draft_revision,
                offset,
            ),
        ])
            .then(([published, result]) => {
                if (cancelled) return

                const objectives = Object.fromEntries(
                    published.structure.units.flatMap((unit) =>
                        unit.topics.flatMap((topic) =>
                            topic.objectives.map((objective) => [
                                objective.objective_id,
                                objective.title,
                            ]),
                        ),
                    ),
                )

                setPublished(published)
                setTitles(objectives)
                setPage(result)
            })
            .catch((reason: unknown) => {
                if (!cancelled) {
                    setError(
                        reason instanceof Error
                            ? reason.message
                            : 'Unable to load questions',
                    )
                }
            })

        return () => {
            cancelled = true
        }
    }, [curriculum.curriculum_id, curriculum.draft_revision, offset, reload])

    function refreshQuestions() {
        setEditor(null)
        setError('')
        setPage(null)
        setReload((value) => value + 1)
    }

    async function changeStatus(
        itemId: string,
        action: 'verify' | 'retire',
    ) {
        if (busy) return

        if (
            action === 'retire' &&
            !window.confirm('Retire this question from future practice?')
        ) {
            return
        }

        setBusy(true)
        setError('')

        try {
            if (action === 'verify') {
                await verifyAssessmentItem(itemId)
            } else {
                await retireAssessmentItem(itemId)
            }

            refreshQuestions()
        } catch (reason: unknown) {
            setError(
                reason instanceof Error
                    ? reason.message
                    : 'Unable to update question',
            )
        } finally {
            setBusy(false)
        }
    }

    return (
        <section className="workspace-section">
            {published && !editor && (
                <button
                    className="primary-button"
                    disabled={busy}
                    onClick={() => setEditor({ item: null })}
                >
                    Create question
                </button>
            )}

            {published && editor && (
                <QuestionEditor
                    key={editor.item?.item_id ?? 'new'}
                    published={published}
                    item={editor.item}
                    onSaved={refreshQuestions}
                    onCancel={() => setEditor(null)}
                />
            )}
            {error && (
                <p className="error-message" role="alert">{error}</p>
            )}

            {!page && !error && (
                <p role="status">Loading questions…</p>
            )}

            {page && (
                <>
                    <p>
                        {page.total} {page.total === 1 ? 'question' : 'questions'}
                        {' · '}Revision {curriculum.draft_revision}
                    </p>

                    {page.items.length === 0 && (
                        <p className="empty-state">No questions authored yet.</p>
                    )}

                    {page.items.map((item) => (
                        <article className="question-card" key={item.item_id}>
                            <div className="question-card-heading">
                                <h3>
                                    {item.question_content?.prompt ?? 'Unvalidated question'}
                                </h3>

                                <span className={`question-status ${item.status}`}>
                                    {item.status}
                                </span>
                            </div>

                            <p>{titles[item.objective_id] ?? 'Learning objective'}</p>

                            <div className="question-details">
                                <span>{item.difficulty}</span>
                                <span>{item.origin.replace(/_/g, ' ')}</span>
                                {item.verification_metadata?.classification_skill_code && (
                                    <span>
                                        {item.verification_metadata.classification_skill_code}
                                    </span>
                                )}
                                {item.verification_metadata?.alignment_type && (
                                    <span>
                                        {item.verification_metadata.alignment_type} mapping
                                    </span>
                                )}
                            </div>

                            {item.status === 'rejected' && (
                                <p className="error-message">
                                    {item.verification_metadata?.reason.replace(/_/g, ' ')}
                                </p>
                            )}
                            <div className="question-actions">
                                {(item.status === 'draft' || item.status === 'rejected') && (
                                    <>
                                        <button
                                            className="secondary-button"
                                            disabled={busy || editor !== null}
                                            onClick={() => setEditor({ item })}
                                        >
                                            Edit
                                        </button>

                                        <button
                                            className="primary-button"
                                            disabled={busy || editor !== null}
                                            onClick={() => void changeStatus(item.item_id, 'verify')}
                                        >
                                            Verify question
                                        </button>
                                    </>
                                )}

                                {item.status === 'validated' && (
                                    <button
                                        className="secondary-button"
                                        disabled={busy || editor !== null}
                                        onClick={() => void changeStatus(item.item_id, 'retire')}
                                    >
                                        Retire
                                    </button>
                                )}
                            </div>
                        </article>
                    ))}

                    <div className="question-pagination">
                        {offset > 0 && (
                            <button
                                className="secondary-button"
                                onClick={() => {
                                    setPage(null)
                                    setError('')
                                    setOffset(Math.max(0, offset - 50))
                                }}
                            >
                                Previous
                            </button>
                        )}

                        {offset + page.items.length < page.total && (
                            <button
                                className="secondary-button"
                                onClick={() => {
                                    setPage(null)
                                    setError('')
                                    setOffset(offset + 50)
                                }}
                            >
                                Next
                            </button>
                        )}
                    </div>
                </>
            )}
        </section>


    )
}

export default function QuestionBank() {
    const [curricula, setCurricula] =
        useState<OwnedCurriculum[] | null>(null)
    const { parts, go } = useWorkspaceNavigation()
    const selectedId = parts[1] ?? ''
    function setSelectedId(id: string) { go(id ? ['questions', id] : ['questions']) }
    useEffect(() => {
        if (!selectedId && curricula?.[0]) go(['questions', curricula[0].curriculum_id], '', true)
    }, [selectedId, curricula, go])
    const [error, setError] = useState('')

    useEffect(() => {
        let cancelled = false

        loadOwnedCurricula()
            .then((items) => {
                if (cancelled) return

                setCurricula(items)
            })
            .catch((reason: unknown) => {
                if (!cancelled) {
                    setError(
                        reason instanceof Error
                            ? reason.message
                            : 'Unable to load curricula',
                    )
                }
            })

        return () => {
            cancelled = true
        }
    }, [])

    const selected = curricula?.find(
        (curriculum) => curriculum.curriculum_id === selectedId,
    )

    return (
        <section>
            <div className="page-heading">
                <h1>Question Bank</h1>
                <p>Review assessment questions for your published curricula.</p>
            </div>

            {error && (
                <p className="error-message" role="alert">{error}</p>
            )}

            {!curricula && !error && (
                <p role="status">Loading curricula…</p>
            )}

            {curricula?.length === 0 && (
                <p className="empty-state">No published curricula available.</p>
            )}

            {curricula && curricula.length > 0 && (
                <label className="curriculum-selector">
                    Curriculum
                    <select
                        value={selectedId}
                        onChange={(event) => setSelectedId(event.target.value)}
                    >
                        {curricula.map((curriculum) => (
                            <option
                                key={curriculum.curriculum_id}
                                value={curriculum.curriculum_id}
                            >
                                {curriculum.title}
                            </option>
                        ))}
                    </select>
                </label>
            )}

            {curricula && selectedId && !selected && <p role="alert" className="error-message">This curriculum is not available in your question bank.</p>}
            {selected && (
                <CurriculumQuestions
                    key={`${selected.curriculum_id}-${selected.draft_revision}`}
                    curriculum={selected}
                />
            )}
        </section>
    )
}