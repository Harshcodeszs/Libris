import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

let vite
const priorStorage = globalThis.localStorage
before(async () => {
  vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } })
})
after(async () => { await vite?.close(); globalThis.localStorage = priorStorage })

test('integrated book routes render without reading browser-local records', async () => {
  globalThis.localStorage = { getItem() { throw new Error('Local records must not be read') } }
  const { default: App } = await vite.ssrLoadModule('/src/App.jsx')
  const { AuthContext } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
  const { ToastProvider } = await vite.ssrLoadModule('/src/context/ToastContext.jsx')
  for (const [route, role, expected] of [
    ['/catalog', 'student', 'Browse the Collection'],
    ['/catalog/12', 'student', 'Loading book'],
    ['/books', 'librarian', 'Manage Books'],
  ]) {
    const html = renderToStaticMarkup(createElement(MemoryRouter, { initialEntries: [route] },
      createElement(AuthContext.Provider, {
        value: { status: 'full', user: { id: 1, role, firstName: 'Test', lastName: 'Reader', name: 'Test Reader' } },
      }, createElement(ToastProvider, null, createElement(App)))))
    assert.match(html, new RegExp(expected))
    assert.doesNotMatch(html, /Domain integration pending/)
  }
})

test('catalog and detail do not import local book or borrowing operations', async () => {
  for (const screen of ['src/pages/student/Catalog.jsx', 'src/pages/student/BookDetail.jsx']) {
    const source = await readFile(screen, 'utf8')
    assert.doesNotMatch(source, /from ['"].*\/(?:db|rules|borrowOperations)['"]/)
    assert.doesNotMatch(source, /requestBorrowRecord|canBorrow\(/)
  }
  const staff = await readFile('src/pages/librarian/ManageBooks.jsx', 'utf8')
  assert.doesNotMatch(staff, /from ['"].*\/bookOperations['"]/)
  assert.match(staff, /Copy status/)
})
