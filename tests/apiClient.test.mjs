import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { ApiError, apiRequest } from '../src/lib/apiClient.js'

const originalFetch = globalThis.fetch
const originalDocument = globalThis.document
const originalLocalStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')

afterEach(() => {
  globalThis.fetch = originalFetch
  globalThis.document = originalDocument
  if (originalLocalStorage) Object.defineProperty(globalThis, 'localStorage', originalLocalStorage)
  else delete globalThis.localStorage
})

function response(status, body, headers = { 'content-type': 'application/json' }) {
  return new Response(body === null ? null : JSON.stringify(body), { status, headers })
}

test('GET uses the same-origin API path and cookies without accessing localStorage', async () => {
  let captured
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: { getItem() { throw Error('localStorage must not be read') } },
  })
  globalThis.fetch = async (url, options) => {
    captured = { url, options }
    return response(200, { account_id: 7, role: 'Student' })
  }
  assert.deepEqual(await apiRequest('/auth/me'), { account_id: 7, role: 'Student' })
  assert.equal(captured.url, '/api/auth/me')
  assert.equal(captured.options.credentials, 'same-origin')
  assert.equal(captured.options.method, 'GET')
  assert.equal(captured.options.headers.has('x-csrf-token'), false)
  assert.equal(captured.options.headers.has('Authorization'), false)
})

test('query values are encoded without changing the same-origin path', async () => {
  let url
  globalThis.fetch = async (path) => {
    url = path
    return response(200, { items: [] })
  }
  await apiRequest('/books', { query: { q: 'a & b', limit: 20, offset: 0 } })
  assert.equal(url, '/api/books?q=a+%26+b&limit=20&offset=0')
})

test('writes mirror the readable CSRF cookie and serialize JSON without exposing the session cookie', async () => {
  globalThis.document = { cookie: 'other=ignored; lblms_csrf=one%2Btwo; lblms_session=not-readable' }
  let captured
  globalThis.fetch = async (url, options) => {
    captured = { url, options }
    return response(200, { next_step: 'full' }, { 'content-type': 'application/json', 'set-cookie': 'lblms_session=rotated' })
  }
  assert.deepEqual(await apiRequest('/auth/change-password', {
    method: 'POST', body: { current_password: 'old', new_password: 'new' },
  }), { next_step: 'full' })
  assert.equal(captured.options.headers.get('x-csrf-token'), 'one+two')
  assert.equal(captured.options.headers.get('content-type'), 'application/json')
  assert.equal(captured.options.headers.has('cookie'), false)
  assert.equal(captured.options.headers.has('authorization'), false)
  assert.deepEqual(JSON.parse(captured.options.body), { current_password: 'old', new_password: 'new' })
})

test('login without a CSRF cookie does not manufacture a token header', async () => {
  globalThis.document = { cookie: '' }
  globalThis.fetch = async (url, options) => {
    assert.equal(options.headers.has('x-csrf-token'), false)
    return response(200, { next_step: 'mfa_pending' })
  }
  assert.deepEqual(await apiRequest('/auth/login', {
    method: 'POST', body: { email: 'student@gmail.com', password: 'test' },
  }), { next_step: 'mfa_pending' })
})

test('cookie rotation is read again on the next write', async () => {
  globalThis.document = { cookie: 'lblms_csrf=first' }
  const tokens = []
  globalThis.fetch = async (url, options) => {
    tokens.push(options.headers.get('x-csrf-token'))
    globalThis.document.cookie = 'lblms_csrf=second'
    return response(200, { message: 'ok' })
  }
  await apiRequest('/auth/change-password', { method: 'POST' })
  await apiRequest('/auth/logout', { method: 'POST' })
  assert.deepEqual(tokens, ['first', 'second'])
})

test('204 returns no body and does not attempt JSON parsing', async () => {
  globalThis.fetch = async () => new Response(null, { status: 204 })
  assert.equal(await apiRequest('/books/3', { method: 'DELETE' }), null)
})

test('auth, CSRF, conflict and validation failures retain status without leaking response secrets', async () => {
  for (const status of [401, 403, 409, 422]) {
    globalThis.fetch = async () => response(status, { detail: 'Expected error' })
    await assert.rejects(apiRequest('/borrows/requests', { method: 'POST' }), (error) => {
      assert.ok(error instanceof ApiError)
      assert.equal(error.status, status)
      assert.equal(error.message, 'Expected error')
      return true
    })
  }
  globalThis.fetch = async () => response(422, { detail: [{ loc: ['body', 'password'], msg: 'Field required' }] })
  await assert.rejects(apiRequest('/auth/login', { method: 'POST' }), (error) => {
    assert.equal(error.status, 422)
    assert.equal(error.message, 'Invalid request')
    return true
  })
})

test('network failures become generic errors without reflecting request data', async () => {
  globalThis.fetch = async () => { throw new Error('socket URL contains a secret') }
  await assert.rejects(apiRequest('/auth/login', { method: 'POST', body: { password: 'secret' } }), (error) => {
    assert.equal(error.status, 0)
    assert.equal(error.message, 'Network request failed')
    return true
  })
})

test('absolute and unsafe paths are rejected before any cookies can be sent', async () => {
  globalThis.fetch = async () => { throw new Error('must not fetch') }
  for (const path of ['https://evil.example/auth', '//evil.example', '/api/../auth', '/auth?to=//evil']) {
    await assert.rejects(apiRequest(path), /API path must start with/)
  }
})
