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

test('manual setup key comes only from an authenticator URI', async () => {
  const { setupKeyFromUri } = await vite.ssrLoadModule('/src/pages/auth/StaffMfa.jsx')
  assert.equal(setupKeyFromUri('otpauth://totp/Libris:staff?secret=ABC234&issuer=Libris'), 'ABC234')
  assert.equal(setupKeyFromUri('https://elsewhere.example/?secret=ABC234'), '')
  assert.equal(setupKeyFromUri('otpauth://totp/Libris?issuer=Libris'), '')
})

test('the locally rendered enrollment QR encodes the supplied URI without loading an external image', async () => {
  const { EnrollmentCode } = await vite.ssrLoadModule('/src/pages/auth/StaffMfa.jsx')
  const uri = 'otpauth://totp/Libris%3Astaff?secret=ABC234&issuer=Libris'
  const html = renderToStaticMarkup(createElement(EnrollmentCode, { uri }))
  assert.match(html, /<svg/)
  assert.match(html, /ABC234/)
  assert.doesNotMatch(html, /<img|https:\/\//)
})
