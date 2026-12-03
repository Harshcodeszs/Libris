import assert from 'node:assert/strict'
import { after, before, afterEach, test } from 'node:test'
import { createServer } from 'vite'

let vite
let profile
const originalFetch = globalThis.fetch
const originalDocument = globalThis.document
const validForm = { first_name: 'Ada', last_name: 'Reader', contact_number: '09123456789' }

before(async () => {
  vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } })
  profile = await vite.ssrLoadModule('/src/pages/Profile.jsx')
})
after(async () => { await vite?.close() })
afterEach(() => {
  globalThis.fetch = originalFetch
  globalThis.document = originalDocument
})

function response(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status, headers: { 'content-type': 'application/json' },
  })
}

test('failed profile save preserves its backend error and does not refresh identity', async () => {
  let refreshes = 0
  let puts = 0
  let saved = 0
  globalThis.fetch = async (url, options) => {
    assert.equal(url, '/api/students/me')
    assert.equal(options.method, 'PUT')
    puts++
    return response({ detail: 'Invalid student profile' }, 422)
  }
  await assert.rejects(
    profile.submitStudentProfile(validForm, async () => { refreshes++; return { firstName: 'Ada' } }, () => { saved++ }),
    { status: 422, message: 'Invalid student profile' },
  )
  assert.equal(puts, 1)
  assert.equal(refreshes, 0)
  assert.equal(saved, 0)
})

test('network failure does not claim a saved profile or start a refresh', async () => {
  let refreshes = 0
  globalThis.fetch = async () => { throw new Error('offline') }
  await assert.rejects(
    profile.submitStudentProfile(validForm, async () => { refreshes++ }),
    { status: 0, message: 'Network request failed' },
  )
  assert.equal(refreshes, 0)
})

test('saved write followed by refresh failure offers refresh-only recovery without a second PUT', async () => {
  let puts = 0
  let savedWrites = 0
  globalThis.fetch = async (url, options) => {
    assert.equal(url, '/api/students/me')
    assert.equal(options.method, 'PUT')
    puts++
    return response({ student_id: 12, first_name: 'Ada' })
  }
  const saved = await profile.submitStudentProfile(
    validForm,
    async () => { throw new Error('temporarily offline') },
    () => { savedWrites++ },
  )
  assert.deepEqual(saved, { refreshed: false, error: 'temporarily offline' })
  const retried = await profile.refreshSavedProfile(async () => ({ firstName: 'Ada' }))
  assert.deepEqual(retried, { refreshed: true })
  assert.equal(puts, 1)
  assert.equal(savedWrites, 1)
})
