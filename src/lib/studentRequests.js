import { apiRequest } from './apiClient.js'

function studentPath(studentId) {
  if (!Number.isSafeInteger(Number(studentId)) || Number(studentId) < 1
    || String(studentId).trim() !== String(Number(studentId))) {
    throw new TypeError('Provide a valid student ID')
  }
  return `/students/${studentId}`
}

export function listStudents({ q, isActive = true, limit = 20, offset = 0, signal } = {}) {
  return apiRequest('/students', {
    query: { ...(q ? { q } : {}), is_active: isActive, limit, offset },
    signal,
  })
}

export function getStaffStudent(studentId, { signal } = {}) {
  return apiRequest(studentPath(studentId), { signal })
}

export function getMyStudent({ signal } = {}) {
  return apiRequest('/students/me', { signal })
}

export function validateStudentProfile({ first_name, last_name, contact_number }) {
  const first = first_name?.trim()
  const last = last_name?.trim()
  if (!first || !last) throw new Error('First and last name are required')
  let digits = (contact_number || '').replace(/\D/g, '')
  if (digits.startsWith('639') && digits.length === 12) digits = `0${digits.slice(2)}`
  if (!/^09\d{9}$/.test(digits)) throw new Error('Use an 11-digit Philippine mobile number')
  return { first_name: first, last_name: last, contact_number: digits }
}

export function updateMyStudent({ first_name, last_name, contact_number }) {
  return apiRequest('/students/me', {
    method: 'PUT', body: { first_name, last_name, contact_number },
  })
}
