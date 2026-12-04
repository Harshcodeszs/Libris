export function fineAmount(value) {
  if (typeof value !== 'string') throw new TypeError('Enter an exact decimal amount')
  const trimmed = value.trim()
  if (!/^\d{1,12}(?:\.\d{1,2})?$/.test(trimmed)) {
    throw new TypeError('Enter a positive amount with at most two decimal places')
  }
  const [whole, fraction = ''] = trimmed.split('.')
  const normalized = `${BigInt(whole)}.${fraction.padEnd(2, '0')}`
  if (BigInt(whole).toString().length > 8 || normalized === '0.00') {
    throw new TypeError('Fine amount must be between ₱0.01 and ₱99,999,999.99')
  }
  return normalized
}

export function pesoFine(value) {
  if (typeof value !== 'string' || !/^\d+(?:\.\d{1,2})?$/.test(value)) return '—'
  const [whole, fraction = ''] = value.split('.')
  return `₱${new Intl.NumberFormat('en-PH').format(BigInt(whole))}.${fraction.padEnd(2, '0')}`
}

export function fineDate(value) {
  if (!value) return '—'
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return '—'
  const date = new Date(`${value}T00:00:00Z`)
  if (Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== value) return '—'
  return new Intl.DateTimeFormat('en-US', {
    year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC',
  }).format(date)
}
