import { apiRequest } from './apiClient.js'

function bookPath(bookId) {
  if (!Number.isSafeInteger(Number(bookId)) || Number(bookId) < 1 || String(bookId).trim() !== String(Number(bookId))) {
    throw new TypeError('Provide a valid book ID')
  }
  return `/books/${bookId}`
}

export function listBooks({ q, category, status, limit = 20, offset = 0, signal } = {}) {
  return apiRequest('/books', {
    query: {
      ...(q ? { q } : {}),
      ...(category && category !== 'all' ? { category } : {}),
      ...(status && status !== 'all' ? { status } : {}),
      limit,
      offset,
    },
    signal,
  })
}

export function getBook(bookId, { signal } = {}) {
  return apiRequest(bookPath(bookId), { signal })
}

export function createBook(form) {
  return apiRequest('/books', { method: 'POST', body: form })
}

export function updateBook(bookId, form) {
  return apiRequest(bookPath(bookId), { method: 'PUT', body: form })
}

export function deleteBook(bookId) {
  return apiRequest(bookPath(bookId), { method: 'DELETE' })
}
