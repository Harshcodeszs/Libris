import { apiRequest } from './apiClient.js'

const statuses = new Set(['pending', 'active', 'returned', 'cancelled', 'rejected'])

function positiveId(value) {
  if (!Number.isSafeInteger(Number(value)) || Number(value) < 1
    || String(value).trim() !== String(Number(value))) throw new TypeError('Provide a valid ID')
  return Number(value)
}

function filters({ status, q, offset = 0, limit = 20, signal } = {}) {
  if (status !== undefined && !statuses.has(status)) throw new TypeError('Provide a valid status')
  if (!Number.isSafeInteger(offset) || offset < 0 || !Number.isSafeInteger(limit) || limit < 1 || limit > 100) {
    throw new TypeError('Provide a valid page')
  }
  if (q && q.trim().length > 100) throw new TypeError('Search must be at most 100 characters')
  return { query: { ...(status ? { status } : {}), ...(q?.trim() ? { q: q.trim() } : {}), limit, offset }, signal }
}

export function listMyBorrows(options = {}) {
  return apiRequest('/borrows/mine', filters(options))
}

export function listStaffBorrows({ studentId, bookId, ...options } = {}) {
  const request = filters(options)
  if (studentId !== undefined) request.query.student_id = positiveId(studentId)
  if (bookId !== undefined) request.query.book_id = positiveId(bookId)
  // Keep related-entity filters ahead of pagination.
  const { status, student_id, book_id, q, limit, offset } = request.query
  request.query = {
    ...(status ? { status } : {}),
    ...(student_id ? { student_id } : {}),
    ...(book_id ? { book_id } : {}),
    ...(q ? { q } : {}), limit, offset,
  }
  return apiRequest('/borrows', request)
}

export function getBorrow(id, { signal } = {}) {
  return apiRequest(`/borrows/${positiveId(id)}`, { signal })
}

export function requestBorrow(bookId) {
  return apiRequest('/borrows/requests', { method: 'POST', body: { book_id: positiveId(bookId) } })
}

function transition(id, action, body) {
  return apiRequest(`/borrows/${positiveId(id)}/${action}`, { method: 'POST', ...(body ? { body } : {}) })
}

export function cancelBorrow(id) { return transition(id, 'cancel') }
export function approveBorrow(id) { return transition(id, 'approve') }
export function rejectBorrow(id, reason) {
  if (reason && reason.trim().length > 500) throw new TypeError('Reason must be at most 500 characters')
  return transition(id, 'reject', { reason: reason?.trim() || null })
}
export function issueDeskBorrow(studentId, bookId) {
  return apiRequest('/borrows/desk', {
    method: 'POST', body: { student_id: positiveId(studentId), book_id: positiveId(bookId) },
  })
}
export function returnBorrow(id) { return transition(id, 'return') }
