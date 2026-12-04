import assert from 'node:assert/strict'
import { after, afterEach, before, test } from 'node:test'
import { createServer } from 'vite'

let vite, requests
const originalFetch = globalThis.fetch
const originalDocument = globalThis.document
before(async () => {
  vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } })
  requests = await vite.ssrLoadModule('/src/lib/fineRequests.js')
})
after(async () => { await vite?.close() })
afterEach(() => { globalThis.fetch = originalFetch; globalThis.document = originalDocument })
const reply = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { 'content-type': 'application/json' },
})

test('owned and staff Fine reads keep recorded and estimate routes separate', async () => {
  const urls = []
  globalThis.fetch = async (url) => { urls.push(url); return reply({ items: [], total: 0, recorded_totals: {} }) }
  await requests.listMyFines({ q: 'book', status: 'unpaid', reason: 'Damaged', offset: 20 })
  await requests.listStaffFines({ studentId: 12, status: 'paid' })
  await requests.listMyEstimates({ offset: 20 })
  await requests.listStaffEstimates({ studentId: 12 })
  assert.deepEqual(urls, [
    '/api/fines/mine?q=book&status=unpaid&reason=Damaged&limit=20&offset=20',
    '/api/fines?status=paid&student_id=12&limit=20&offset=0',
    '/api/fines/mine/overdue-estimates?limit=20&offset=20',
    '/api/fines/overdue-estimates?student_id=12&limit=20&offset=0',
  ])
})

test('issuance and settlement send only decimal strings and session-derived attribution', async () => {
  globalThis.document = { cookie: 'lblms_csrf=csrf-value' }
  const sent = []
  globalThis.fetch = async (url, options) => {
    sent.push([url, options.method, options.body && JSON.parse(options.body)])
    assert.equal(options.headers.get('x-csrf-token'), 'csrf-value')
    return reply({ fine_id: 1 })
  }
  await requests.issueFine({ studentId: 12, borrowId: 34, reason: 'Damaged', amount: '001.20' })
  await requests.payFine(3)
  await requests.waiveFine(4)
  assert.deepEqual(sent, [
    ['/api/fines', 'POST', { student_id: 12, borrow_id: 34, reason: 'Damaged', amount: '1.20' }],
    ['/api/fines/3/pay', 'POST', undefined],
    ['/api/fines/4/waive', 'POST', undefined],
  ])
})

test('invalid IDs, manual Overdue and imprecise amounts never reach the API', () => {
  let calls = 0
  globalThis.fetch = async () => { calls++; return reply({}) }
  assert.throws(() => requests.issueFine({ studentId: 12, reason: 'Overdue', amount: '5.00' }))
  assert.throws(() => requests.issueFine({ studentId: 12, reason: 'Lost', amount: '1.005' }))
  assert.throws(() => requests.issueFine({ studentId: 12, reason: 'Lost', amount: 1.01 }))
  assert.throws(() => requests.payFine('3/waive'))
  assert.throws(() => requests.listMyFines({ status: 'wrong' }))
  assert.equal(calls, 0)
})

test('exact loan lookup exhausts broad search pages before reporting matches', async () => {
  const offsets = []
  globalThis.fetch = async (url) => {
    offsets.push(Number(new URL(url, 'http://localhost').searchParams.get('offset')))
    const offset = offsets.at(-1)
    return reply({
      total: 3,
      items: offset === 0
        ? [{ fine_id: 1, borrow_id: 112, amount: '10.00' }, { fine_id: 2, borrow_id: 12, amount: '1.25' }]
        : [{ fine_id: 3, borrow_id: 12, amount: '2.50' }],
    })
  }
  const fines = await requests.findLoanFines(12, { staff: false })
  assert.deepEqual(fines.map((fine) => fine.fine_id), [2, 3])
  assert.deepEqual(offsets, [0, 2])
})

test('failed later lookup page rejects rather than presenting incomplete totals', async () => {
  let calls = 0
  globalThis.fetch = async () => {
    calls++
    return calls === 1 ? reply({ total: 2, items: [{ borrow_id: 12, fine_id: 1 }] })
      : reply({ detail: 'offline' }, 503)
  }
  await assert.rejects(requests.findLoanFines(12, { staff: true }), { status: 503 })
})

test('per-loan estimate lookup reads every page and filters exact borrow ID', async () => {
  const offsets = []
  globalThis.fetch = async (url) => {
    const offset = Number(new URL(url, 'http://localhost').searchParams.get('offset'))
    offsets.push(offset)
    return reply({ total: 2, as_of_date: '2026-12-04', items: offset
      ? [{ borrow: { borrow_id: 12 }, estimated_amount: '5.00' }]
      : [{ borrow: { borrow_id: 112 }, estimated_amount: '50.00' }] })
  }
  assert.equal((await requests.findLoanEstimate(12, { staff: false })).estimated_amount, '5.00')
  assert.deepEqual(offsets, [0, 1])
})

test('per-loan estimate page failure rejects without an estimated amount', async () => {
  let calls = 0
  globalThis.fetch = async () => ++calls === 1
    ? reply({ total: 2, items: [{ borrow: { borrow_id: 12 } }] })
    : reply({ detail: 'offline' }, 503)
  await assert.rejects(requests.findLoanEstimate(12, { staff: true }), { status: 503 })
})

test('inactive Student selector is explicitly supported for historical fine issuance', async () => {
  const { listStudents } = await vite.ssrLoadModule('/src/lib/studentRequests.js')
  let url
  globalThis.fetch = async (path) => { url = path; return reply({ items: [], total: 0 }) }
  await listStudents({ isActive: false })
  assert.match(url, /is_active=false/)
})

test('loan lookup rejects changing pagination totals rather than claiming a complete result', async () => {
  let calls = 0
  globalThis.fetch = async () => ++calls === 1
    ? reply({ total: 3, items: [{ borrow_id: 12, fine_id: 1 }] })
    : reply({ total: 1, items: [] })
  await assert.rejects(requests.findLoanFines(12), /changed|incomplete/i)
})
