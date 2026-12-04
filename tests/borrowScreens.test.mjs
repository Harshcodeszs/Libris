import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { readFile } from 'node:fs/promises'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

let vite
before(async () => { vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } }) })
after(async () => { await vite?.close() })

test('borrowing and student dashboard routes open only for full authorized sessions without browser records', async () => {
  const previous = globalThis.localStorage
  try {
    globalThis.localStorage = { getItem() { throw new Error('Local borrowing data read') } }
    const { default: App } = await vite.ssrLoadModule('/src/App.jsx')
    const { AuthContext } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
    const { ToastProvider } = await vite.ssrLoadModule('/src/context/ToastContext.jsx')
    function view(path, role, status = 'full') {
      return renderToStaticMarkup(createElement(MemoryRouter, { initialEntries: [path] },
        createElement(AuthContext.Provider, { value: {
          status, user: { id: 192021, role, firstName: 'A', lastName: 'B', name: 'A B' },
        } }, createElement(ToastProvider, null, createElement(App)))))
    }
    assert.match(view('/loans', 'student'), /Borrowing History/)
    assert.match(view('/loans', 'librarian'), /Borrow and Return/)
    assert.match(view('/requests', 'superlibrarian'), /Borrow Requests/)
    assert.doesNotMatch(view('/requests', 'student'), /Borrow Requests/)
    assert.doesNotMatch(view('/loans', 'librarian', 'restricted'), /Borrow and Return/)
    assert.match(view('/fines', 'student'), /Fines and Payments/)
    assert.match(view('/student', 'student'), /Your current loans/)
    assert.doesNotMatch(view('/student', 'librarian'), /Your current loans/)
  } finally { globalThis.localStorage = previous }
})

test('authenticated borrowing screens avoid local helpers and client-defined due dates', async () => {
  for (const path of [
    'src/pages/student/Catalog.jsx', 'src/pages/student/BookDetail.jsx', 'src/pages/student/MyLoans.jsx',
    'src/pages/librarian/ManageRequests.jsx', 'src/pages/librarian/ManageLoans.jsx',
    'src/pages/librarian/ManageBooks.jsx', 'src/pages/librarian/ManageStudents.jsx',
  ]) {
    const source = await readFile(path, 'utf8')
    assert.doesNotMatch(source, /from ['"].*\/(?:borrowOperations|rules|db)['"]/)
  }
  const loans = await readFile('src/pages/librarian/ManageLoans.jsx', 'utf8')
  assert.doesNotMatch(loans, /type="date"|dueDate: addDaysISO|overdueFineEstimate/)
  const requests = await readFile('src/pages/librarian/ManageRequests.jsx', 'utf8')
  assert.doesNotMatch(requests, /addDaysISO\(todayISO\(\)/)
  const books = await readFile('src/pages/librarian/ManageBooks.jsx', 'utf8')
  assert.match(books, /listStaffBorrows\(\{[^}]*bookId:/)
  const students = await readFile('src/pages/librarian/ManageStudents.jsx', 'utf8')
  assert.match(students, /listStaffBorrows\(\{[^}]*studentId:/)
})

test('student and staff loan states distinguish all backend statuses without local rules', async () => {
  const { studentBorrowState, staffBorrowState } = await vite.ssrLoadModule('/src/lib/borrowDates.js')
  const now = new Date('2026-12-03T15:30:00Z')
  assert.equal(studentBorrowState({ status: 'pending' }, now).label, 'Awaiting approval')
  assert.equal(studentBorrowState({ status: 'rejected' }, now).label, 'Declined')
  assert.equal(studentBorrowState({ status: 'cancelled' }, now).label, 'Cancelled')
  assert.equal(studentBorrowState({ status: 'returned', due_date: '2026-12-01T00:00:00Z' }, now).label, 'Returned')
  assert.equal(studentBorrowState({ status: 'active', due_date: '2026-12-01T00:00:00Z' }, now).label, 'Overdue')
  assert.equal(staffBorrowState({ status: 'active', due_date: '2026-12-03T16:00:00Z' }, now).label, 'Due in 1d')
})
