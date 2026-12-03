import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import * as auth from '../src/lib/authRequests.js'

const originalFetch = globalThis.fetch
const originalDocument = globalThis.document
afterEach(() => {
  globalThis.fetch = originalFetch
  globalThis.document = originalDocument
})

function capture(status = 200, result = { message: 'ok' }) {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, method: init.method, body: init.body && JSON.parse(init.body), csrf: init.headers.get('x-csrf-token') })
    return new Response(JSON.stringify(result), { status, headers: { 'content-type': 'application/json' } })
  }
  return calls
}

test('login uses the backend next step and does not require a CSRF cookie', async () => {
  globalThis.document = { cookie: '' }
  const calls = capture(200, { next_step: 'mfa_pending' })
  assert.deepEqual(await auth.login('staff@example.com', 'not-a-real-password'), { next_step: 'mfa_pending' })
  assert.deepEqual(calls, [{ url: '/api/auth/login', method: 'POST', body: { email: 'staff@example.com', password: 'not-a-real-password' }, csrf: null }])
})

test('restore uses full-session identity and its role-specific backend profile', async () => {
  const calls = capture()
  globalThis.fetch = async (url, init) => {
    calls.push({ url, method: init.method })
    const value = url === '/api/auth/me'
      ? { account_id: 2, profile_id: 4, role: 'Superlibrarian', email: 'admin@example.com', must_change_password: false }
      : { librarian_id: 4, first_name: 'A', last_name: 'B', role: 'Superlibrarian', email: 'admin@example.com', processed_loan_count: 10 }
    return new Response(JSON.stringify(value), { status: 200, headers: { 'content-type': 'application/json' } })
  }
  assert.deepEqual(await auth.loadUser(), {
    id: 4, accountId: 2, role: 'superlibrarian', firstName: 'A', lastName: 'B',
    name: 'A B', email: 'admin@example.com', mustChangePassword: false, isVerified: true,
    contactNumber: '', maxLoan: 5, createdAt: undefined, activeCount: undefined,
    unpaidTotal: undefined, processedLoanCount: 10,
  })
  assert.deepEqual(calls.map((call) => call.url), ['/api/auth/me', '/api/librarians/me'])
})

test('unknown role is refused before fetching a profile', async () => {
  const calls = capture(200, { role: 'Administrator', account_id: 1 })
  await assert.rejects(auth.loadUser(), /Unsupported account role/)
  assert.equal(calls.length, 1)
})

test('password change, enrollment, confirm and verify mirror rotated CSRF cookie per request', async () => {
  globalThis.document = { cookie: 'lblms_csrf=first' }
  const calls = capture()
  await auth.changePassword('old', 'new')
  globalThis.document.cookie = 'lblms_csrf=second'
  await auth.enrollMfa()
  await auth.confirmMfa('012345')
  await auth.verifyMfa('023456')
  assert.deepEqual(calls.map(({ url, method, body, csrf }) => [url, method, body, csrf]), [
    ['/api/auth/change-password', 'POST', { current_password: 'old', new_password: 'new' }, 'first'],
    ['/api/auth/mfa/enroll', 'POST', undefined, 'second'],
    ['/api/auth/mfa/confirm', 'POST', { code: '012345' }, 'second'],
    ['/api/auth/mfa/verify', 'POST', { code: '023456' }, 'second'],
  ])
})

test('registration and recovery use generic backend contracts, never local email lookup', async () => {
  const calls = capture(202, { message: 'If eligible, a link has been sent' })
  await auth.register({ firstName: 'J', lastName: 'D', email: 'j@gmail.com', contactNumber: '09171234567', password: 'Secret123' })
  await auth.resendVerification('j@gmail.com')
  await auth.forgotPassword('j@gmail.com')
  await auth.verifyEmail('token-example')
  await auth.resetPassword('token-example', 'Secret456')
  assert.deepEqual(calls.map(({ url, body }) => [url, body]), [
    ['/api/auth/register', { first_name: 'J', last_name: 'D', email: 'j@gmail.com', contact_number: '09171234567', password: 'Secret123' }],
    ['/api/auth/resend-verification', { email: 'j@gmail.com' }],
    ['/api/auth/forgot-password', { email: 'j@gmail.com' }],
    ['/api/auth/verify-email', { token: 'token-example' }],
    ['/api/auth/reset-password', { token: 'token-example', new_password: 'Secret456' }],
  ])
})

test('registration sends the same normalized mobile number that local validation accepts', async () => {
  const calls = capture(202, { message: 'Check your email' })
  await auth.register({ firstName: 'J', lastName: 'D', email: 'j@gmail.com', contactNumber: '9171234567', password: 'Secret123' })
  assert.equal(calls[0].body.contact_number, '09171234567')
})

test('logout is a CSRF-protected POST', async () => {
  globalThis.document = { cookie: 'lblms_csrf=sample' }
  const calls = capture()
  await auth.logout()
  assert.deepEqual(calls, [{ url: '/api/auth/logout', method: 'POST', body: undefined, csrf: 'sample' }])
})
