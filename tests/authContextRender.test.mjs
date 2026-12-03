import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

let vite
before(async () => {
  vite = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
})
after(async () => { await vite?.close() })

test('initial session renders loading rather than trusting browser-local identity', async () => {
  const { AuthProvider, useAuth } = await vite.ssrLoadModule('/src/context/AuthContext.jsx')
  function Status() {
    const { status, user, isAuthenticated } = useAuth()
    return createElement('p', null, `${status}:${String(user)}:${isAuthenticated}`)
  }
  assert.equal(renderToStaticMarkup(createElement(AuthProvider, null, createElement(Status))), '<p>loading:null:false</p>')
})
