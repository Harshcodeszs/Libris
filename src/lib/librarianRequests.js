import { apiRequest } from './apiClient.js'

function librarianPath(id, writable = false) {
  if (!Number.isSafeInteger(Number(id)) || Number(id) < 1
    || String(id).trim() !== String(Number(id))) {
    throw new TypeError('Provide a valid librarian ID')
  }
  if (writable && Number(id) === 1209021) throw new Error('The Superlibrarian account is protected')
  return `/librarians/${id}`
}

export function listLibrarians({ q, offset = 0, signal } = {}) {
  return apiRequest('/librarians', {
    query: { ...(q?.trim() ? { q: q.trim() } : {}), role: 'Librarian', is_active: true, limit: 20, offset },
    signal,
  })
}

export function getLibrarian(id, { signal } = {}) {
  return apiRequest(librarianPath(id), { signal })
}

function payload(form, creating) {
  const first_name = form.firstName?.trim()
  const last_name = form.lastName?.trim()
  const email = form.email?.trim().toLowerCase()
  if (!first_name || !last_name) throw new Error('First and last name are required.')
  if (first_name.length > 100 || last_name.length > 100) throw new Error('Names must be at most 100 characters.')
  if (!email || email.length > 255 || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
    throw new Error('Enter a valid email address.')
  }
  const result = { first_name, last_name, email }
  if (creating || form.password) {
    const password = form.password || ''
    if (password.length < 8 || password.length > 128 || !/[a-zA-Z]/.test(password) || !/\d/.test(password)) {
      throw new Error('Temporary password needs 8–128 characters, a letter, and a number.')
    }
    if (password !== form.confirmPassword) throw new Error('Passwords must match.')
    result.temporary_password = password
  } else if (form.confirmPassword) {
    throw new Error('Passwords must match.')
  }
  return result
}

export function createLibrarian(form) {
  return apiRequest('/librarians', { method: 'POST', body: payload(form, true) })
}

export function updateLibrarian(id, form) {
  const path = librarianPath(id, true)
  return apiRequest(path, { method: 'PUT', body: payload(form, false) })
}

export function deactivateLibrarian(id) {
  return apiRequest(librarianPath(id, true), { method: 'DELETE' })
}
