import assert from 'node:assert/strict'
import { after, afterEach, before, test } from 'node:test'
import { createServer } from 'vite'

let vite
let librarians
const previousFetch = globalThis.fetch
const previousDocument = globalThis.document
before(async () => {
  vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } })
  librarians = await vite.ssrLoadModule('/src/lib/librarianRequests.js')
})
after(async () => { await vite?.close() })
afterEach(() => { globalThis.fetch = previousFetch; globalThis.document = previousDocument })

function response(payload, status = 200) {
  return new Response(payload === null ? null : JSON.stringify(payload), {
    status, headers: payload === null ? {} : { 'content-type': 'application/json' },
  })
}

test('directory requests only active regular librarians and forwards page and cancellation', async () => {
  const controller = new AbortController()
  globalThis.fetch = async (url, init) => {
    assert.equal(url, '/api/librarians?q=A+%26+B&role=Librarian&is_active=true&limit=20&offset=20')
    assert.equal(init.method, 'GET')
    assert.equal(init.credentials, 'same-origin')
    assert.equal(init.signal, controller.signal)
    return response({ items: [], total: 21, limit: 20, offset: 20 })
  }
  assert.equal((await librarians.listLibrarians({ q: 'A & B', offset: 20, signal: controller.signal })).total, 21)
})

test('detail reads a safe backend ID and never uses local records', async () => {
  let calls = 0
  const controller = new AbortController()
  globalThis.fetch = async (url, init) => {
    calls++
    assert.equal(url, '/api/librarians/1209022')
    assert.equal(init.signal, controller.signal)
    return response({ librarian_id: 1209022 })
  }
  assert.equal((await librarians.getLibrarian(1209022, { signal: controller.signal })).librarian_id, 1209022)
  assert.throws(() => librarians.getLibrarian('1209022/../1'), /valid librarian ID/)
  assert.equal(calls, 1)
})

test('create, edit, and deactivate use CSRF and transmit only allowed fields', async () => {
  globalThis.document = { cookie: 'lblms_csrf=secret' }
  const requests = []
  globalThis.fetch = async (url, init) => {
    requests.push({ url, init })
    return init.method === 'DELETE' ? response(null, 204) : response({ librarian_id: 1209022 })
  }
  const form = { firstName: ' Ada ', lastName: ' Reader ', email: ' ADA@EXAMPLE.COM ', password: 'TempPass123', confirmPassword: 'TempPass123', role: 'Superlibrarian' }
  await librarians.createLibrarian(form)
  await librarians.updateLibrarian(1209022, { ...form, password: '', confirmPassword: '' })
  await librarians.updateLibrarian(1209022, form)
  assert.equal(await librarians.deactivateLibrarian(1209022), null)
  assert.deepEqual(requests.map(({ url, init }) => [url, init.method]), [
    ['/api/librarians', 'POST'],
    ['/api/librarians/1209022', 'PUT'],
    ['/api/librarians/1209022', 'PUT'],
    ['/api/librarians/1209022', 'DELETE'],
  ])
  assert.deepEqual(JSON.parse(requests[0].init.body), {
    first_name: 'Ada', last_name: 'Reader', email: 'ada@example.com', temporary_password: 'TempPass123',
  })
  assert.deepEqual(JSON.parse(requests[1].init.body), {
    first_name: 'Ada', last_name: 'Reader', email: 'ada@example.com',
  })
  assert.deepEqual(JSON.parse(requests[2].init.body), JSON.parse(requests[0].init.body))
  for (const { init } of requests) assert.equal(init.headers.get('x-csrf-token'), 'secret')
})

test('invalid input and protected ID are rejected before any request', () => {
  let calls = 0
  globalThis.fetch = async () => { calls++; return response({}) }
  const form = { firstName: 'Ada', lastName: 'Reader', email: 'ada@example.com', password: 'TempPass123', confirmPassword: 'TempPass123' }
  assert.throws(() => librarians.createLibrarian({ ...form, password: 'short1' }), /8–128|8-128/)
  assert.throws(() => librarians.createLibrarian({ ...form, firstName: 'x'.repeat(101) }), /100/)
  assert.throws(() => librarians.createLibrarian({ ...form, email: 'invalid' }), /email/i)
  assert.throws(() => librarians.createLibrarian({ ...form, confirmPassword: 'different' }), /match/)
  assert.throws(() => librarians.updateLibrarian(1209021, { ...form, password: '' }), /protected/i)
  assert.throws(() => librarians.deactivateLibrarian(1209021), /protected/i)
  assert.equal(calls, 0)
})

test('403, 404, 409, 422 and offline errors propagate without local fallback', async () => {
  for (const status of [403, 404, 409, 422]) {
    globalThis.fetch = async () => response({ detail: `Backend ${status}` }, status)
    await assert.rejects(librarians.getLibrarian(1209022), { status, message: `Backend ${status}` })
  }
  globalThis.fetch = async () => { throw new Error('offline') }
  await assert.rejects(librarians.listLibrarians(), { status: 0, message: 'Network request failed' })
})
