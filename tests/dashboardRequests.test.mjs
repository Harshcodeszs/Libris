import assert from 'node:assert/strict'
import { after, afterEach, before, test } from 'node:test'
import { createServer } from 'vite'

let vite, dashboard
const originalFetch = globalThis.fetch
const reply = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { 'content-type': 'application/json' },
})
before(async () => {
  vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } })
  dashboard = await vite.ssrLoadModule('/src/lib/dashboardRequests.js')
})
after(async () => { await vite?.close() })
afterEach(() => { globalThis.fetch = originalFetch })

test('staff cards use filtered server totals, not preview item counts or fine estimates', async () => {
  const paths = []
  globalThis.fetch = async (url) => {
    paths.push(url)
    if (url.includes('/borrows/overdue-summary')) return reply({
      total: 29, as_of_date: '2026-12-04',
      items: Array.from({ length: 5 }, (_, index) => ({ borrow_id: index + 1 })),
    })
    if (url.includes('/fines?')) return reply({ total: 9, items: [], recorded_totals: { unpaid: '120.35', unpaid_count: 9 } })
    if (url.includes('/students?')) return reply({ total: 37, items: [] })
    if (url.includes('/books?')) return reply({ total: url.includes('status=Available') ? 7 : 51, items: [] })
    if (url.includes('/borrows?')) return reply({ total: url.includes('status=active') ? 14 : 6, items: [] })
    throw Error(url)
  }
  const data = await dashboard.loadStaffDashboard()
  assert.equal(data.books, 51)
  assert.equal(data.available, 7)
  assert.equal(data.activeLoans, 14)
  assert.equal(data.overdueLoans, 29)
  assert.equal(data.unpaidFinesTotal, '120.35')
  assert.equal(data.students, 37)
  assert(paths.some((path) => path.includes('/borrows/overdue-summary')))
  assert(!paths.some((path) => path.includes('overdue-estimates')))
})

test('failed and incomplete student pages remain unknown, not zero', async () => {
  globalThis.fetch = async (url) => {
    if (url.includes('/borrows/mine?')) return reply({ total: 2, items: [{ borrow_id: 1, status: 'active' }] })
    if (url.includes('/students/me')) return reply({ max_loan: 5 })
    if (url.includes('/fines/mine?')) return reply({}, 503)
    return reply({ total: 0, items: [], recorded_totals: { unpaid: '0.00', unpaid_count: 0 } })
  }
  const data = await dashboard.loadStudentDashboard()
  assert.equal(data.active, null)
  assert.equal(data.unpaidFinesTotal, null)
  assert.equal(data.maxLoan, 5)
})

test('super directory must be complete before reporting initial-password count', async () => {
  globalThis.fetch = async (url) => {
    if (url.includes('/librarians?')) return reply({ total: 21, items: [{ librarian_id: 1, must_change_password: true, processed_loan_count: 4 }] })
    return reply({ total: 0, items: [], recorded_totals: { unpaid: '0.00', unpaid_count: 0 }, as_of_date: '2026-12-04' })
  }
  const data = await dashboard.loadSuperDashboard()
  assert.equal(data.pendingSetup, null)
  assert.equal(data.workload, null)
})
