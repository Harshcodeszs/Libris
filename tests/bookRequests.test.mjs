import assert from 'node:assert/strict'
import { after, before, afterEach, test } from 'node:test'
import { createServer } from 'vite'

let vite
let books
const previousFetch = globalThis.fetch
const previousDocument = globalThis.document

before(async () => {
  vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } })
  books = await vite.ssrLoadModule('/src/lib/bookRequests.js')
})
after(async () => { await vite?.close() })
afterEach(() => {
  globalThis.fetch = previousFetch
  globalThis.document = previousDocument
})

function response(payload, status = 200) {
  return new Response(payload === null ? null : JSON.stringify(payload), {
    status,
    headers: payload === null ? {} : { 'content-type': 'application/json' },
  })
}

test('list books sends bounded search, category, status and page to the authenticated API', async () => {
  const requests = []
  globalThis.fetch = async (url, init) => {
    requests.push({ url, init })
    return response({ items: [{ book_id: 7, title: 'Atlas' }], total: 102, limit: 20, offset: 20 })
  }
  const result = await books.listBooks({ q: 'A & B', category: 'Science', status: 'Available', limit: 20, offset: 20 })
  assert.equal(result.total, 102)
  assert.deepEqual(result.items.map((item) => item.book_id), [7])
  assert.equal(requests[0].url, '/api/books?q=A+%26+B&category=Science&status=Available&limit=20&offset=20')
  assert.equal(requests[0].init.credentials, 'same-origin')
  assert.equal(requests[0].init.method, 'GET')
})

test('book detail uses a backend ID and rejects malformed IDs before any request', async () => {
  let calls = 0
  globalThis.fetch = async (url) => { calls++; assert.equal(url, '/api/books/12'); return response({ book_id: 12 }) }
  assert.equal((await books.getBook(12)).book_id, 12)
  assert.throws(() => books.getBook('12/../5'), /valid book ID/)
  assert.equal(calls, 1)
})

test('staff create, edit and soft-delete use CSRF-protected API writes without local storage', async () => {
  const requests = []
  globalThis.document = { cookie: 'lblms_csrf=abc123' }
  globalThis.fetch = async (url, init) => {
    requests.push({ url, init })
    return init.method === 'DELETE' ? response(null, 204) : response({ book_id: 12, status: 'Available' })
  }
  const form = { title: 'Atlas', author: 'A Writer', category: 'Science', status: 'Available' }
  await books.createBook(form)
  await books.updateBook(12, form)
  assert.equal(await books.deleteBook(12), null)
  assert.deepEqual(requests.map(({ url, init }) => [url, init.method]), [
    ['/api/books', 'POST'], ['/api/books/12', 'PUT'], ['/api/books/12', 'DELETE'],
  ])
  for (const { init } of requests) assert.equal(init.headers.get('x-csrf-token'), 'abc123')
  assert.deepEqual(JSON.parse(requests[0].init.body), form)
})

test('backend conflicts and invalid data surface their status without a browser-local fallback', async () => {
  globalThis.fetch = async () => response({ detail: 'Resolve pending requests or active loans first' }, 409)
  await assert.rejects(books.deleteBook(2), { status: 409, message: 'Resolve pending requests or active loans first' })
})

test('forbidden, missing, invalid and offline responses never substitute local books', async () => {
  for (const [status, action] of [
    [403, () => books.createBook({ title: 'Atlas', author: 'A', category: 'Science' })],
    [404, () => books.getBook(12)],
    [422, () => books.updateBook(12, { title: '', author: 'A', category: 'Science' })],
  ]) {
    globalThis.fetch = async () => response({ detail: `Backend ${status}` }, status)
    await assert.rejects(action(), { status, message: `Backend ${status}` })
  }
  globalThis.fetch = async () => { throw new Error('offline') }
  await assert.rejects(books.listBooks(), { status: 0, message: 'Network request failed' })
})
