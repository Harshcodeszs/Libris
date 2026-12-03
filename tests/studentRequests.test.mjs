import assert from 'node:assert/strict'
import { after, before, afterEach, test } from 'node:test'
import { createServer } from 'vite'

let vite
let students
const previousFetch = globalThis.fetch
const previousDocument = globalThis.document
before(async () => {
  vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } })
  students = await vite.ssrLoadModule('/src/lib/studentRequests.js')
})
after(async () => { await vite?.close() })
afterEach(() => { globalThis.fetch = previousFetch; globalThis.document = previousDocument })

function response(payload, status = 200) {
  return new Response(JSON.stringify(payload), { status, headers: { 'content-type': 'application/json' } })
}

test('staff directory searches the active backend page and forwards cancellation', async () => {
  const controller = new AbortController()
  globalThis.fetch = async (url, init) => {
    assert.equal(url, '/api/students?q=A+%26+B&is_active=true&limit=20&offset=20')
    assert.equal(init.credentials, 'same-origin')
    assert.equal(init.signal, controller.signal)
    return response({ items: [], total: 25, limit: 20, offset: 20 })
  }
  assert.equal((await students.listStudents({ q: 'A & B', limit: 20, offset: 20, signal: controller.signal })).total, 25)
})

test('detail rejects unsafe IDs without requesting or falling back to local records', async () => {
  let calls = 0
  globalThis.fetch = async (url) => { calls++; assert.equal(url, '/api/students/12'); return response({ student_id: 12 }) }
  assert.equal((await students.getStaffStudent(12)).student_id, 12)
  assert.throws(() => students.getStaffStudent('12/../5'), /valid student ID/)
  assert.equal(calls, 1)
})

test('student self-update sends only allowed fields with same-origin CSRF and reads own profile', async () => {
  globalThis.document = { cookie: 'lblms_csrf=abc123' }
  globalThis.fetch = async (url, init) => {
    if (init.method === 'GET') { assert.equal(url, '/api/students/me'); return response({ student_id: 12 }) }
    assert.equal(url, '/api/students/me')
    assert.equal(init.method, 'PUT')
    assert.equal(init.headers.get('x-csrf-token'), 'abc123')
    assert.deepEqual(JSON.parse(init.body), { first_name: 'Ada', last_name: 'Reader', contact_number: '09123456789' })
    return response({ student_id: 12 })
  }
  assert.equal((await students.getMyStudent()).student_id, 12)
  assert.equal((await students.updateMyStudent({ first_name: 'Ada', last_name: 'Reader', contact_number: '09123456789', email: 'ignored@example.com' })).student_id, 12)
})

test('role, validation, missing and network errors propagate without a local fallback', async () => {
  for (const status of [401, 403, 404, 422]) {
    globalThis.fetch = async () => response({ detail: `Backend ${status}` }, status)
    await assert.rejects(students.getStaffStudent(12), { status, message: `Backend ${status}` })
  }
  globalThis.fetch = async () => { throw new Error('offline') }
  await assert.rejects(students.listStudents(), { status: 0, message: 'Network request failed' })
})

test('profile validation rejects blank names and bare ten-digit phones but accepts country-code format', () => {
  assert.deepEqual(students.validateStudentProfile({ first_name: ' Ada ', last_name: ' Reader ', contact_number: '+63 912 345 6789' }), {
    first_name: 'Ada', last_name: 'Reader', contact_number: '09123456789',
  })
  assert.throws(() => students.validateStudentProfile({ first_name: ' ', last_name: 'Reader', contact_number: '09123456789' }), /name/i)
  assert.throws(() => students.validateStudentProfile({ first_name: 'Ada', last_name: 'Reader', contact_number: '9123456789' }), /11-digit/)
})
