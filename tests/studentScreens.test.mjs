import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

let vite
const previousStorage = globalThis.localStorage
before(async () => { vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } }) })
after(async () => { await vite?.close(); globalThis.localStorage = previousStorage })

test('staff directory and student profile render without browser-local records', async () => {
  globalThis.localStorage = { getItem() { throw new Error('Local records must not be read') } }
  const { default: App } = await vite.ssrLoadModule('/src/App.jsx')
  const { AuthContext } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
  const { ToastProvider } = await vite.ssrLoadModule('/src/context/ToastContext.jsx')
  for (const role of ['librarian', 'superlibrarian']) {
    const html = renderToStaticMarkup(createElement(MemoryRouter, { initialEntries: ['/students'] },
      createElement(AuthContext.Provider, { value: { status: 'full', user: { id: 1, role, firstName: 'A', lastName: 'B', name: 'A B' } } },
        createElement(ToastProvider, null, createElement(App)))))
    assert.match(html, /Student Directory/)
    assert.doesNotMatch(html, /Domain integration pending/)
  }
  const html = renderToStaticMarkup(createElement(MemoryRouter, { initialEntries: ['/profile'] },
    createElement(AuthContext.Provider, { value: { status: 'full', user: { id: 1, role: 'student', firstName: 'A', lastName: 'B', name: 'A B', email: 'a@b.com' } } },
      createElement(ToastProvider, null, createElement(App)))))
  assert.match(html, /Save changes/)
})

test('student role cannot view the staff directory', async () => {
  const { default: App } = await vite.ssrLoadModule('/src/App.jsx')
  const { AuthContext } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
  const html = renderToStaticMarkup(createElement(MemoryRouter, { initialEntries: ['/students'] },
    createElement(AuthContext.Provider, { value: { status: 'full', user: { id: 1, role: 'student', name: 'A B' } } }, createElement(App))))
  assert.doesNotMatch(html, /Student Directory/)
})

test('loaded-only student summaries use exact cents and never inflate to directory totals', async () => {
  const { summarizeLoadedStudents } = await vite.ssrLoadModule('/src/pages/librarian/ManageStudents.jsx')
  assert.deepEqual(summarizeLoadedStudents([
    { active_count: 1, unpaid_total: '0.10' },
    { active_count: 0, unpaid_total: '0.20' },
  ]), { withLoans: 1, withFines: 2, totalUnpaidCents: 30 })
})
