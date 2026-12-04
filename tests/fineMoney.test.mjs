import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { createServer } from 'vite'

let vite, money
before(async () => {
  vite = await createServer({ appType: 'custom', server: { middlewareMode: true, hmr: false } })
  money = await vite.ssrLoadModule('/src/lib/fineMoney.js')
})
after(async () => { await vite?.close() })

test('decimal input is normalized without floating-point conversion or rounding', () => {
  assert.equal(money.fineAmount('001.2'), '1.20')
  assert.equal(money.fineAmount('0.01'), '0.01')
  assert.equal(money.fineAmount('99999999.99'), '99999999.99')
  for (const value of ['1.005', '0', '-1', '100000000.00', 'Infinity', '']) {
    assert.throws(() => money.fineAmount(value))
  }
  assert.throws(() => money.fineAmount(1.2))
})

test('format string amounts exactly including large cents and date-only values', () => {
  assert.equal(money.pesoFine('100000000.01'), '₱100,000,000.01')
  assert.equal(money.pesoFine('0.00'), '₱0.00')
  assert.equal(money.pesoFine('1.20'), '₱1.20')
  assert.equal(money.fineDate('2026-12-04'), 'Dec 4, 2026')
  assert.equal(money.fineDate(null), '—')
})
