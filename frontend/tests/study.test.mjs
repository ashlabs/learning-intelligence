import test from 'node:test'
import assert from 'node:assert/strict'
import { recentObjectiveAttempts, approvedStudyResources } from '../src/services/study.ts'

test('objective recap is scoped to the current objective and published revision', () => {
  const entries = [
    { objective_id: 'a', curriculum_revision: 3, assessment_attempt_id: 'recent' },
    { objective_id: 'b', curriculum_revision: 3, assessment_attempt_id: 'unrelated' },
    { objective_id: 'a', curriculum_revision: 2, assessment_attempt_id: 'earlier-revision' },
    { objective_id: 'a', curriculum_revision: 3, assessment_attempt_id: 'older' },
  ]
  assert.deepEqual(recentObjectiveAttempts(entries, 'a', 3).map(e => e.assessment_attempt_id), ['recent', 'older'])
  assert.deepEqual(recentObjectiveAttempts(entries, 'a', 3, 1).map(e => e.assessment_attempt_id), ['recent'])
  assert.deepEqual(recentObjectiveAttempts(entries, 'missing', 3), [])
})

test('only valid HTTPS approved provider URLs are displayed; duplicates are removed', () => {
  const entries = [
    { url: 'https://openstax.org/books/prealgebra-2e/pages/3-1-intro' },
    { url: 'https://openstax.org/books/prealgebra-2e/pages/3-1-intro' },
    { url: 'http://openstax.org/books/prealgebra-2e/pages/3-1-intro' },
    { url: 'https://openstax.org.attacker.example/' },
    { url: 'https://foo:bar@openstax.org/' },
    { url: 'javascript:alert(1)' },
    { url: 'not a URL' },
  ]
  assert.deepEqual(approvedStudyResources(entries), [entries[0]])
})
