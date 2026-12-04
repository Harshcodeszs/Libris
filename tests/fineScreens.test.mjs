import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

let vite
before(async () => { vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } }) })
after(async () => { await vite?.close() })

test('only full-session Student and Staff Fine routes open without local records; dashboards remain gated', async () => {
  const prior = globalThis.localStorage
  try {
    globalThis.localStorage = { getItem() { throw new Error('Fine screen read browser records') } }
    const { default: App } = await vite.ssrLoadModule('/src/App.jsx')
    const { AuthContext } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
    const { ToastProvider } = await vite.ssrLoadModule('/src/context/ToastContext.jsx')
    const view = (path, role, status = 'full') => renderToStaticMarkup(
      createElement(MemoryRouter, { initialEntries: [path] },
        createElement(AuthContext.Provider, { value: {
          status, user: { id: 9, role, name: 'Reader', firstName: 'A', lastName: 'B' },
        } }, createElement(ToastProvider, null, createElement(App)))),
    )
    assert.match(view('/fines', 'student'), /Fines and Payments/)
    assert.match(view('/fines', 'librarian'), /Issue a fine/)
    assert.doesNotMatch(view('/fines', 'librarian', 'restricted'), /Issue a fine/)
    assert.match(view('/student', 'student'), /Domain integration pending/)
  } finally { globalThis.localStorage = prior }
})

test('opened fine screens do not import local rules and prohibit manual Overdue', async () => {
  for (const path of ['src/pages/student/MyFines.jsx', 'src/pages/librarian/ManageFines.jsx']) {
    const text = await readFile(path, 'utf8')
    assert.doesNotMatch(text, /from ['"].*\/(?:rules|fineOperations|db)['"]/)
  }
  const staff = await readFile('src/pages/librarian/ManageFines.jsx', 'utf8')
  assert.match(staff, /\['Damaged', 'Lost'\]\.map/)
  assert.match(staff, /Return loan first/)
  const students = await readFile('src/pages/librarian/ManageStudents.jsx', 'utf8')
  assert.match(students, /listStaffFines/)
})
