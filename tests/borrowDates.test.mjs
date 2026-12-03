import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { createServer } from 'vite'

let vite, dates
before(async () => {
  vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } })
  dates = await vite.ssrLoadModule('/src/lib/borrowDates.js')
})
after(async () => { await vite?.close() })

test('Manila calendar boundaries do not depend on the browser local date', () => {
  const now = new Date('2026-12-03T15:30:00Z') // 23:30 Manila
  assert.equal(dates.manilaDaysUntil('2026-12-03T16:30:00Z', now), 1)
  assert.equal(dates.manilaDaysUntil('2026-12-01T16:30:00Z', now), -1)
  assert.equal(dates.manilaDaysUntil('2026-12-03T15:59:00Z', now), 0)
  assert.equal(dates.formatManilaDate('2026-12-03T16:30:00Z'), 'Dec 4, 2026')
  assert.equal(dates.formatManilaDate(null), '—')
})
