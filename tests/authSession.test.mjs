import assert from 'node:assert/strict'
import { test } from 'node:test'
import { initialAuth, authReducer, authDestination, mayEnterStep, shouldRefreshOnFocus, requireNextStep } from '../src/context/authState.js'

test('session starts unresolved and never treats an unknown cookie as authentication', () => {
  assert.deepEqual(initialAuth, { status: 'loading', user: null, nextStep: null })
  assert.equal(authDestination(initialAuth), null)
})

test('restricted steps cannot authorize a protected page', () => {
  for (const [step, destination] of [
    ['password_change', '/change-password'],
    ['mfa_enroll', '/staff/mfa'],
    ['mfa_pending', '/staff/mfa'],
  ]) {
    const state = authReducer(initialAuth, { type: 'restricted', step })
    assert.deepEqual(state, { status: 'restricted', nextStep: step, user: null })
    assert.equal(authDestination(state), destination)
  }
})

test('a full response needs a verified profile before any role is granted', () => {
  const state = authReducer(initialAuth, { type: 'full', user: { id: 8, role: 'student' } })
  assert.equal(state.status, 'full')
  assert.equal(authDestination(state), '/student')
})

test('expired, failed and signed-out sessions cannot retain previous identity', () => {
  const full = authReducer(initialAuth, { type: 'full', user: { id: 3, role: 'librarian' } })
  assert.deepEqual(authReducer(full, { type: 'anonymous' }), { status: 'anonymous', user: null, nextStep: null })
  assert.deepEqual(authReducer(full, { type: 'unavailable' }), { status: 'unavailable', user: null, nextStep: null })
})

test('unknown next steps fail closed instead of assigning a role', () => {
  assert.throws(() => authReducer(initialAuth, { type: 'restricted', step: 'unknown' }), /Unsupported sign-in step/)
})

test('restricted staff may access only their current challenge, never a full-session page', () => {
  const change = authReducer(initialAuth, { type: 'restricted', step: 'password_change' })
  const pending = authReducer(initialAuth, { type: 'restricted', step: 'mfa_pending' })
  assert.equal(mayEnterStep(change, 'password_change'), true)
  assert.equal(mayEnterStep(change, 'mfa'), false)
  assert.equal(mayEnterStep(pending, 'mfa'), true)
  assert.equal(mayEnterStep(pending, 'password_change'), false)
  assert.equal(mayEnterStep(authReducer(initialAuth, { type: 'full', user: { role: 'student' } }), 'mfa'), false)
})

test('returning from an authenticator app does not demote a restricted session via /auth/me', () => {
  assert.equal(shouldRefreshOnFocus('restricted'), false)
  assert.equal(shouldRefreshOnFocus('full'), true)
  assert.equal(shouldRefreshOnFocus('anonymous'), true)
})

test('unrecognized server step is rejected before entering the React render cycle', () => {
  assert.equal(requireNextStep('full'), 'full')
  assert.equal(requireNextStep('mfa_enroll'), 'mfa_enroll')
  assert.throws(() => requireNextStep('staff_admin'), /Unsupported sign-in step/)
  assert.throws(() => requireNextStep(undefined), /Unsupported sign-in step/)
})
