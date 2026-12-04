import { apiRequest } from './apiClient.js'
import { listBooks } from './bookRequests.js'
import { listMyBorrows, listStaffBorrows } from './borrowRequests.js'
import { listMyFines, listStaffFines } from './fineRequests.js'
import { getMyStudent, listStudents } from './studentRequests.js'

function checked(page) {
  if (!Number.isSafeInteger(page?.total) || page.total < 0 || !Array.isArray(page.items)
    || page.items.length > page.total) throw new Error('Dashboard read is incomplete')
  return page
}

async function count(request) { return checked(await request()).total }

async function allPages(request, key) {
  const items = []
  let total
  let asOfDate
  const ids = new Set()
  do {
    const page = checked(await request({ limit: 100, offset: items.length }))
    if (total !== undefined && total !== page.total) throw new Error('Dashboard pages changed; retry')
    if (asOfDate !== undefined && page.as_of_date !== asOfDate) {
      throw new Error('Dashboard estimate date changed; retry')
    }
    asOfDate = page.as_of_date
    total = page.total
    if (page.items.length === 0 && items.length < total) throw new Error('Dashboard read is incomplete')
    for (const item of page.items) {
      const id = typeof key === 'function' ? key(item) : item[key]
      if (id == null || ids.has(id)) throw new Error('Dashboard pages overlap; retry')
      ids.add(id)
      items.push(item)
    }
    if (items.length > total) throw new Error('Dashboard read is incomplete')
  } while (items.length < total)
  return items
}

async function resolve(fields) {
  const entries = Object.entries(fields)
  const results = await Promise.allSettled(entries.map(([, request]) => request()))
  return Object.fromEntries(entries.map(([name], index) => [
    name, results[index].status === 'fulfilled' ? results[index].value : null,
  ]))
}

function fineTotals(response) {
  const totals = response.recorded_totals
  if (!totals || !/^\d+\.\d{2}$/.test(totals.unpaid)
    || !Number.isSafeInteger(totals.unpaid_count)) throw new Error('Fine totals unavailable')
  return { amount: totals.unpaid, count: totals.unpaid_count }
}

export async function loadStudentDashboard(signal) {
  return resolve({
    maxLoan: async () => {
      const student = await getMyStudent({ signal })
      if (!Number.isSafeInteger(student.max_loan) || student.max_loan < 1) throw Error('Loan limit unavailable')
      return student.max_loan
    },
    active: () => allPages((page) => listMyBorrows({ ...page, status: 'active', signal }), 'borrow_id'),
    pending: () => allPages((page) => listMyBorrows({ ...page, status: 'pending', signal }), 'borrow_id'),
    fines: async () => fineTotals(checked(await listMyFines({ limit: 1, signal }))),
    estimates: () => allPages((page) => apiRequest('/fines/mine/overdue-estimates', { query: page, signal }), (item) => item.borrow?.borrow_id),
    suggestions: async () => checked(await listBooks({ status: 'Available', limit: 20, signal })).items,
  }).then(({ fines, ...rest }) => ({
    ...rest, unpaidFinesTotal: fines?.amount ?? null, unpaidFinesCount: fines?.count ?? null,
  }))
}

export async function loadStaffDashboard(signal) {
  const fields = {
    books: () => count(() => listBooks({ limit: 1, signal })),
    available: () => count(() => listBooks({ status: 'Available', limit: 1, signal })),
    damaged: () => count(() => listBooks({ status: 'Damaged', limit: 1, signal })),
    borrowed: () => count(() => listBooks({ status: 'Borrowed', limit: 1, signal })),
    activeLoans: () => count(() => listStaffBorrows({ status: 'active', limit: 1, signal })),
    pendingRequests: () => count(() => listStaffBorrows({ status: 'pending', limit: 1, signal })),
    returnedTotal: () => count(() => listStaffBorrows({ status: 'returned', limit: 1, signal })),
    overdue: async () => {
      const response = await apiRequest('/borrows/overdue-summary', { signal })
      if (!Number.isSafeInteger(response?.total) || response.total < 0 || !Array.isArray(response.items)
        || !response.as_of_date || response.items.length > 5
        || response.items.length !== Math.min(5, response.total)) throw Error('Overdue summary unavailable')
      return response
    },
    fines: async () => fineTotals(checked(await listStaffFines({ limit: 1, signal }))),
    students: () => count(() => listStudents({ limit: 1, signal })),
  }
  const { overdue, fines, ...rest } = await resolve(fields)
  return {
    ...rest, overdueLoans: overdue?.total ?? null, overdueItems: overdue?.items ?? null,
    unpaidFinesTotal: fines?.amount ?? null, unpaidFinesCount: fines?.count ?? null,
  }
}

export async function loadSuperDashboard(signal) {
  const [stats, directory] = await Promise.all([
    loadStaffDashboard(signal),
    resolve({
      staff: () => allPages((page) => apiRequest('/librarians', {
        query: { role: 'Librarian', is_active: true, ...page }, signal,
      }), 'librarian_id'),
    }),
  ])
  const workload = directory.staff?.every((item) =>
    Number.isSafeInteger(item.processed_loan_count) && typeof item.must_change_password === 'boolean'
  ) ? directory.staff : null
  return {
    ...stats, workload, librarians: workload?.length ?? null,
    pendingSetup: workload?.filter((item) => item.must_change_password).length ?? null,
  }
}
