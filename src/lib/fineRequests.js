import { apiRequest } from './apiClient.js'
import { fineAmount } from './fineMoney.js'

const statuses = new Set(['unpaid', 'paid', 'waived'])
const reasons = new Set(['Overdue', 'Damaged', 'Lost'])

function id(value) {
  if (!Number.isSafeInteger(Number(value)) || Number(value) < 1 || String(value).trim() !== String(Number(value))) {
    throw new TypeError('Provide a valid ID')
  }
  return Number(value)
}

function page({ q, status, reason, offset = 0, limit = 20, signal } = {}) {
  if (status !== undefined && !statuses.has(status)) throw new TypeError('Invalid fine status')
  if (reason !== undefined && !reasons.has(reason)) throw new TypeError('Invalid fine reason')
  if (q && (typeof q !== 'string' || q.trim().length > 100)) throw new TypeError('Invalid fine search')
  if (!Number.isSafeInteger(offset) || offset < 0 || !Number.isSafeInteger(limit) || limit < 1 || limit > 100) {
    throw new TypeError('Invalid fine page')
  }
  return {
    query: { ...(q?.trim() ? { q: q.trim() } : {}), ...(status ? { status } : {}),
      ...(reason ? { reason } : {}), limit, offset },
    signal,
  }
}

export function listMyFines(options) { return apiRequest('/fines/mine', page(options)) }
export function listStaffFines({ studentId, ...options } = {}) {
  const request = page(options)
  const { limit, offset, ...filters } = request.query
  request.query = { ...filters, ...(studentId !== undefined ? { student_id: id(studentId) } : {}), limit, offset }
  return apiRequest('/fines', request)
}
export function listMyEstimates(options) {
  const { query, signal } = page(options)
  return apiRequest('/fines/mine/overdue-estimates', { query: { limit: query.limit, offset: query.offset }, signal })
}
export function listStaffEstimates({ studentId, ...options } = {}) {
  const { query, signal } = page(options)
  return apiRequest('/fines/overdue-estimates', {
    query: { ...(studentId !== undefined ? { student_id: id(studentId) } : {}),
      limit: query.limit, offset: query.offset }, signal,
  })
}
export function getFine(fineId, { signal } = {}) {
  return apiRequest(`/fines/${id(fineId)}`, { signal })
}
export function issueFine({ studentId, borrowId, reason, amount }) {
  if (reason !== 'Damaged' && reason !== 'Lost') throw new TypeError('Manual fines must be Damaged or Lost')
  const body = { student_id: id(studentId),
    ...(borrowId !== undefined && borrowId !== null && borrowId !== '' ? { borrow_id: id(borrowId) } : {}),
    reason, amount: fineAmount(amount) }
  return apiRequest('/fines', { method: 'POST', body })
}
export function payFine(fineId) {
  return apiRequest(`/fines/${id(fineId)}/pay`, { method: 'POST' })
}
export function waiveFine(fineId) {
  return apiRequest(`/fines/${id(fineId)}/waive`, { method: 'POST' })
}

export async function findLoanFines(borrowId, { staff = false, signal } = {}) {
  const target = id(borrowId)
  const results = []
  let offset = 0
  let total
  do {
    const response = await (staff ? listStaffFines : listMyFines)({
      q: String(target), limit: 100, offset, signal,
    })
    if (!Array.isArray(response.items) || !Number.isSafeInteger(response.total)
      || (total !== undefined && response.total !== total)
      || (response.items.length === 0 && response.total > offset)) {
      throw new Error('Fine history is incomplete; retry the read')
    }
    results.push(...response.items.filter((item) => item.borrow_id === target))
    offset += response.items.length
    total = response.total
  } while (offset < total)
  return results
}

export async function findLoanEstimate(borrowId, { staff = false, signal } = {}) {
  const target = id(borrowId)
  let offset = 0
  let match = null
  let asOfDate
  let total
  while (true) {
    const response = await (staff ? listStaffEstimates : listMyEstimates)({
      limit: 100, offset, signal,
    })
    if (!Array.isArray(response.items) || !Number.isSafeInteger(response.total)
      || (total !== undefined && response.total !== total)
      || (response.items.length === 0 && response.total > offset)
      || (asOfDate && response.as_of_date !== asOfDate)) {
      throw new Error('Overdue estimates are incomplete or changed; retry the read')
    }
    asOfDate = response.as_of_date
    total = response.total
    match = response.items.find((item) => item.borrow?.borrow_id === target) || match
    offset += response.items.length
    if (offset >= response.total) return match
  }
}
