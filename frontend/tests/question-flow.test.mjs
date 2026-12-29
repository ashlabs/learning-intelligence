import test from 'node:test'
import assert from 'node:assert/strict'
import { questionTransition } from '../src/services/questionFlow.ts'

const correct = {
  blocked: false,
  hasPresentation: true,
  verified: true,
  correct: true,
  scopeAssessment: false,
  remainingObjectives: 0,
  requested: false,
}

test('verified correct answers automatically advance ordinary practice', () => {
  assert.equal(questionTransition(correct), 'automatic')
})

test('scope reassessment advances until the final supported question', () => {
  assert.equal(questionTransition({ ...correct, scopeAssessment: true, remainingObjectives: 1 }), 'automatic')
  assert.equal(questionTransition({ ...correct, scopeAssessment: true }), 'complete')
})

test('pending evidence, question generation, or a blocked practice window prevents auto advance', () => {
  assert.equal(questionTransition({ ...correct, blocked: true }), 'none')
})

test('a completed auto request is not automatically repeated', () => {
  assert.equal(questionTransition({ ...correct, requested: true }), 'resume')
})

test('unverified responses or absent presentations never auto advance', () => {
  assert.equal(questionTransition({ ...correct, verified: false }), 'none')
  assert.equal(questionTransition({ ...correct, hasPresentation: false }), 'none')
})

test('incorrect answers keep the formative retry and support options', () => {
  assert.equal(questionTransition({ ...correct, correct: false }), 'continue_learning')
  assert.equal(questionTransition({ ...correct, correct: false, scopeAssessment: true }), 'none')
  assert.equal(questionTransition({ ...correct, correct: false, remainingObjectives: 1 }), 'none')
})
