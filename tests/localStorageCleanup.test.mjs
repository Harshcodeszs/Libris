import assert from 'node:assert/strict'
import { access, readFile, readdir } from 'node:fs/promises'
import { test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

const retired = [
  'auth', 'bookOperations', 'borrowOperations', 'db', 'devAccounts',
  'emptyDatabase', 'fineOperations', 'hash', 'librarianOperations',
  'rules', 'stats', 'studentOperations',
]

async function sources(directory) {
  const entries = await readdir(directory, { withFileTypes: true })
  return (await Promise.all(entries.map(async (entry) => {
    const path = `${directory}/${entry.name}`
    if (entry.isDirectory()) return sources(path)
    return /\.(js|jsx)$/.test(entry.name) ? [path] : []
  }))).flat()
}

test('public landing renders without local storage or simulated live statistics', async () => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  const vite = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  try {
    Object.defineProperty(globalThis, 'localStorage', {
      configurable: true,
      get() { throw Error('Public landing cannot access local storage') },
    })
    const { default: Landing } = await vite.ssrLoadModule('/src/pages/Landing.jsx')
    const html = renderToStaticMarkup(createElement(MemoryRouter, null, createElement(Landing)))
    assert.match(html, /Create a student account/)
    assert.match(html, /How it works/)
    assert.match(html, /illustrative/i)
    assert.match(html, /Your shelf/)
    assert.doesNotMatch(html, /<dt[^>]*>Titles<\/dt>|<dt[^>]*>Students<\/dt>|<dt[^>]*>On loan<\/dt>/)
    assert.doesNotMatch(html, /Nov 10|Due in 6 days/)
  } finally {
    if (previous) Object.defineProperty(globalThis, 'localStorage', previous)
    else delete globalThis.localStorage
    await vite.close()
  }
})

test('retired local database, authentication and operation modules are absent from frontend source', async () => {
  for (const name of retired) {
    await assert.rejects(access(`src/lib/${name}.js`), { code: 'ENOENT' })
  }
  await assert.rejects(access('src/pages/auth/DevAccounts.jsx'), { code: 'ENOENT' })
  for (const path of await sources('src')) {
    const source = await readFile(path, 'utf8')
    assert.doesNotMatch(source, /\blocalStorage\b|\bsessionStorage\b|libris\.db\.v1/, path)
    assert.doesNotMatch(source, /(?:from\s*|import\s*\()['"](?:\.\.?\/)+lib\/(?:auth|db|devAccounts|stats|hash|rules|(?:book|borrow|fine|librarian|student)Operations)(?:\.js)?['"]/, path)
  }
})
