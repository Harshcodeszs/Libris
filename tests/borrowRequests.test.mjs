import assert from 'node:assert/strict'
import { after, afterEach, before, test } from 'node:test'
import { createServer } from 'vite'

let vite, requests
const oldFetch = globalThis.fetch
const oldDocument = globalThis.document
before(async () => {
  vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } })
  requests = await vite.ssrLoadModule('/src/lib/borrowRequests.js')
})
after(async () => { await vite?.close() })
afterEach(() => { globalThis.fetch = oldFetch; globalThis.document = oldDocument })
const reply = (payload) => new Response(JSON.stringify(payload), { headers: { 'content-type': 'application/json' } })

test('student history is owned; staff filters exact Student and copy IDs with bounded pages', async () => {
  const urls = []
  const controller = new AbortController()
  globalThis.fetch = async (url, options) => {
    urls.push(url)
    assert.equal(options.credentials, 'same-origin')
    assert.equal(options.signal, controller.signal)
    return reply({ items: [], total: 0, limit: 20, offset: 0 })
  }
  await requests.listMyBorrows({ status: 'pending', offset: 20, signal: controller.signal })
  await requests.listStaffBorrows({ status: 'active', bookId: 9, studentId: 7, q: 'Ada', signal: controller.signal })
  assert.deepEqual(urls, [
    '/api/borrows/mine?status=pending&limit=20&offset=20',
    '/api/borrows?status=active&student_id=7&book_id=9&q=Ada&limit=20&offset=0',
  ])
})

test('six writes use session-derived actors, CSRF and no client due date', async () => {
  globalThis.document = { cookie: 'lblms_csrf=the-token' }
  const sent = []
  globalThis.fetch = async (url, options) => {
    sent.push([url, options.method, options.body ? JSON.parse(options.body) : undefined])
    assert.equal(options.headers.get('x-csrf-token'), 'the-token')
    return reply({ borrow_id: 42, due_date: '2026-12-17T12:00:00+08:00' })
  }
  await requests.requestBorrow(12)
  await requests.cancelBorrow(42)
  await requests.approveBorrow(42)
  await requests.rejectBorrow(42, ' Shelf check ')
  await requests.issueDeskBorrow(192021, 12)
  await requests.returnBorrow(42)
  assert.deepEqual(sent, [
    ['/api/borrows/requests', 'POST', { book_id: 12 }],
    ['/api/borrows/42/cancel', 'POST', undefined],
    ['/api/borrows/42/approve', 'POST', undefined],
    ['/api/borrows/42/reject', 'POST', { reason: 'Shelf check' }],
    ['/api/borrows/desk', 'POST', { student_id: 192021, book_id: 12 }],
    ['/api/borrows/42/return', 'POST', undefined],
  ])
})

test('reject unsafe IDs and invalid statuses before fetching; network and server errors propagate', async () => {
  let calls = 0
  globalThis.fetch = async () => { calls++; return reply({}) }
  assert.throws(() => requests.approveBorrow('2/return'), /valid/i)
  assert.throws(() => requests.issueDeskBorrow(0, 2), /valid/i)
  assert.throws(() => requests.listMyBorrows({ status: 'missing' }), /status/i)
  assert.equal(calls, 0)
  globalThis.fetch = async () => new Response(JSON.stringify({ detail: 'Copy is not available' }), { status: 409, headers: { 'content-type': 'application/json' } })
  await assert.rejects(requests.requestBorrow(2), { status: 409, message: 'Copy is not available' })
  globalThis.fetch = async () => { throw new Error('offline') }
  await assert.rejects(requests.listMyBorrows(), { status: 0, message: 'Network request failed' })
})
