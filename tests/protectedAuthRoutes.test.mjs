import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

let vite
before(async () => {
  vite = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
})
after(async () => { await vite?.close() })

test('a protected page waits for backend hydration before making a redirect decision', async () => {
  const { AuthProvider } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
  const { default: ProtectedRoute } = await vite.ssrLoadModule('/src/components/layout/ProtectedRoute.jsx')
  const tree = createElement(MemoryRouter, null,
    createElement(AuthProvider, null,
      createElement(ProtectedRoute, null, createElement('p', null, 'Private record'))))
  const html = renderToStaticMarkup(tree)
  assert.match(html, /Checking your session/)
  assert.doesNotMatch(html, /Private record/)
})

test('development account creation is not a routable screen after backend auth cutover', async () => {
  const source = await import('node:fs/promises').then(({ readFile }) => readFile('src/App.jsx', 'utf8'))
  assert.doesNotMatch(source, /path="\/dev\/accounts"/)
})

test('a full backend identity cannot render browser-local domain records even if its numeric ID matches', async () => {
  const { AuthContext } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
  const { default: ProtectedRoute } = await vite.ssrLoadModule('/src/components/layout/ProtectedRoute.jsx')
  const tree = createElement(MemoryRouter, null,
    createElement(AuthContext.Provider, {
      value: { status: 'full', user: { id: 1, role: 'student' }, destination: '/student' },
    }, createElement(ProtectedRoute, { roles: ['student'] },
      createElement('p', null, 'A different local student’s private loans'))))
  const html = renderToStaticMarkup(tree)
  assert.match(html, /Domain integration pending/)
  assert.doesNotMatch(html, /private loans/)
})

test('only an explicitly integrated book route bypasses the domain gate for its authorized role', async () => {
  const { AuthContext } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
  const { default: ProtectedRoute } = await vite.ssrLoadModule('/src/components/layout/ProtectedRoute.jsx')
  function render(role, integrated) {
    return renderToStaticMarkup(createElement(MemoryRouter, null,
      createElement(AuthContext.Provider, {
        value: { status: 'full', user: { id: 7, role }, destination: '/student' },
      }, createElement(ProtectedRoute, { roles: ['student'], integrated },
        createElement('p', null, 'Backend catalog')))))
  }
  assert.match(render('student', true), /Backend catalog/)
  assert.doesNotMatch(render('student', false), /Backend catalog/)
  assert.doesNotMatch(render('librarian', true), /Backend catalog/)
})

test('borrowing and fines are integrated but payment writes remain staff-only for students', async () => {
  const { AuthContext } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
  const { default: App } = await vite.ssrLoadModule('/src/App.jsx')
  const { ToastProvider } = await vite.ssrLoadModule('/src/context/ToastContext.jsx')
  for (const route of ['/loans', '/fines']) {
    const tree = createElement(MemoryRouter, { initialEntries: [route] },
      createElement(AuthContext.Provider, {
        value: { status: 'full', user: { id: 1, role: 'student', name: 'Student', firstName: 'A', lastName: 'B' }, destination: '/student' },
      }, createElement(ToastProvider, null, createElement(App))))
    const html = renderToStaticMarkup(tree)
    if (route === '/loans') {
      assert.match(html, /Borrowing History/)
    } else {
      assert.match(html, /Fines and Payments/)
      assert.doesNotMatch(html, /Pay fine/)
    }
  }
})
