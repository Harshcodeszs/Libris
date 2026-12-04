import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

const source = (path) => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8')
test('all three dashboards read the server, never browser-local statistics', () => {
  for (const path of [
    'pages/student/StudentDashboard.jsx', 'pages/librarian/LibrarianDashboard.jsx',
    'pages/super/SuperDashboard.jsx',
  ]) {
    const text = source(path)
    assert.match(text, /dashboardRequests/)
    assert.doesNotMatch(text, /lib\/(?:db|rules|stats)/)
    assert.match(text, /Retry/)
  }
})
test('dashboard routes remain restricted to their existing roles', () => {
  const app = source('App.jsx')
  for (const role of ['STUDENT', 'LIBRARIAN', 'SUPER']) {
    assert.match(app, new RegExp(`roles=\\{\\[ROLE\\.${role}\\]\\} integrated`))
  }
})
