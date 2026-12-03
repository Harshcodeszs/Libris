import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import { createServer } from 'vite'

test('auth screens do not import browser-local registration or password mutations', async () => {
  for (const screen of ['Login', 'Register', 'VerifyEmail', 'ForgotPassword', 'ResetPassword', 'ChangePassword']) {
    const source = await readFile(`src/pages/auth/${screen}.jsx`, 'utf8')
    assert.doesNotMatch(source, /from ['"]\.\.\/\.\.\/lib\/auth['"]/)
    assert.doesNotMatch(source, /from ['"]\.\.\/\.\.\/lib\/studentOperations['"]/)
  }
})

test('recovery copy uses the server 15-minute reset lifetime', async () => {
  const source = await readFile('src/pages/auth/ForgotPassword.jsx', 'utf8')
  assert.match(source, /15 minutes/)
  assert.doesNotMatch(source, /one hour/)
})

test('registration confirmation describes activation rather than account creation', async () => {
  const source = await readFile('src/pages/auth/Register.jsx', 'utf8')
  assert.match(source, /is activated after you open it/)
  assert.match(source, /Account activated/)
  assert.doesNotMatch(source, /is created after you open it|Account created/)
})

test('profile never invokes browser-only edit or local reset after backend sign-in', async () => {
  const source = await readFile('src/pages/Profile.jsx', 'utf8')
  assert.doesNotMatch(source, /updateOwnProfile|updateStudentAccount|resetDB\(/)
  assert.match(source, /updateMyStudent/)
})

test('signed-in shell distinguishes integrated books, students and Librarians from gated domain screens', async () => {
  const source = await readFile('src/components/layout/AppShell.jsx', 'utf8')
  assert.match(source, /book catalog, student records and Librarian accounts use the backend/i)
  assert.match(source, /Borrowing, fine screens, and other.*\s+library screens remain paused/i)
  assert.doesNotMatch(source, /Library records are browser-local data/)
})

test('registration delivery failure keeps the email so resend is available instead of retrying into 409', async () => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  try {
    const { pendingAfterDeliveryError } = await server.ssrLoadModule('/src/pages/auth/Register.jsx')
    assert.deepEqual(pendingAfterDeliveryError({ status: 503 }, 'j@gmail.com'), { email: 'j@gmail.com', deliveryFailed: true })
    assert.equal(pendingAfterDeliveryError({ status: 409 }, 'j@gmail.com'), null)
  } finally {
    await server.close()
  }
})
