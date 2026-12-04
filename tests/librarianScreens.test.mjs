import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { readFile } from 'node:fs/promises'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

let vite
before(async () => { vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } }) })
after(async () => { await vite?.close() })

async function route(role, status = 'full', path = '/super/librarians') {
  const { default: App } = await vite.ssrLoadModule('/src/App.jsx')
  const { AuthContext } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
  const { ToastProvider } = await vite.ssrLoadModule('/src/context/ToastContext.jsx')
  return renderToStaticMarkup(createElement(MemoryRouter, { initialEntries: [path] },
    createElement(AuthContext.Provider, { value: { status, user: { id: 1, role, name: 'A B', firstName: 'A', lastName: 'B' } } },
      createElement(ToastProvider, null, createElement(App)))))
}

test('only fully authenticated Superlibrarian reaches the backend account screen without local records', async () => {
  const original = globalThis.localStorage
  try {
    globalThis.localStorage = { getItem() { throw new Error('Local records must not be read') } }
    const html = await route('superlibrarian')
    assert.match(html, /Librarian Accounts/)
    assert.match(html, /Loading librarians/)
    assert.doesNotMatch(html, /Domain integration pending/)
    for (const role of ['student', 'librarian']) assert.doesNotMatch(await route(role), /Librarian Accounts/)
    assert.doesNotMatch(await route('superlibrarian', 'restricted'), /Librarian Accounts/)
    assert.match(await route('superlibrarian', 'full', '/super'), /Oversight shortcuts/)
    assert.doesNotMatch(await route('librarian', 'full', '/super'), /Oversight shortcuts/)
  } finally {
    globalThis.localStorage = original
  }
})

test('summaries count loaded accounts only and count password-pending accounts as active', async () => {
  const { summarizeLoadedLibrarians } = await vite.ssrLoadModule('/src/pages/super/ManageLibrarians.jsx')
  assert.deepEqual(summarizeLoadedLibrarians([
    { must_change_password: true, processed_loan_count: 2 },
    { must_change_password: false, processed_loan_count: 5 },
  ]), { pending: 1, processedLoans: 7 })
})

test('screen never imports local helpers and exposes read-only retry after a successful write', async () => {
  const source = await readFile('src/pages/super/ManageLibrarians.jsx', 'utf8')
  assert.doesNotMatch(source, /librarianOperations|localStorage|from ['"].*\/db['"]/)
  assert.match(source, /listLibrarians/)
  assert.match(source, /getLibrarian/)
  assert.match(source, /deactivateLibrarian/)
  assert.match(source, /refresh (?:the )?directory|Retry directory load/i)
  assert.match(source, /revoke.*access|access.*revoked/i)
  assert.match(source, /historical records.*preserved/i)
  assert.match(source, /reactivation is currently unsupported/i)
})
