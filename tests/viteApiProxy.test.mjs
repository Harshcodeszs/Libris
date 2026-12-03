import assert from 'node:assert/strict'
import { createServer as createHttpServer } from 'node:http'
import { test } from 'node:test'
import { createServer as createViteServer } from 'vite'
import config from '../vite.config.js'

test('same-origin /api proxy preserves Origin and Set-Cookie while stripping only the prefix', async () => {
  const upstream = createHttpServer((request, response) => {
    assert.equal(request.url, '/auth/login')
    assert.equal(request.headers.origin, 'http://localhost:5173')
    response.writeHead(200, {
      'content-type': 'application/json',
      'set-cookie': 'lblms_csrf=test; Path=/; SameSite=Lax',
    })
    response.end(JSON.stringify({ next_step: 'full' }))
  })
  await new Promise((resolve) => upstream.listen(0, '127.0.0.1', resolve))
  const target = `http://127.0.0.1:${upstream.address().port}`
  let vite
  try {
    const proxy = config.server.proxy?.['^/api(?:/|$)']
    assert.ok(proxy, 'Vite needs an /api gateway')
    assert.equal(proxy.target, 'http://127.0.0.1:8000')
    vite = await createViteServer({
      configFile: false,
      plugins: config.plugins,
      server: { host: '127.0.0.1', port: 0, strictPort: false, proxy: {
        '^/api(?:/|$)': { ...proxy, target },
      } },
    })
    await vite.listen()
    const address = vite.httpServer.address()
    const result = await fetch(`http://127.0.0.1:${address.port}/api/auth/login`, {
      method: 'POST',
      headers: { origin: 'http://localhost:5173' },
    })
    assert.equal(result.status, 200)
    assert.deepEqual(await result.json(), { next_step: 'full' })
    assert.match(result.headers.get('set-cookie'), /^lblms_csrf=test;/)
  } finally {
    await vite?.close()
    await new Promise((resolve) => upstream.close(resolve))
  }
})
