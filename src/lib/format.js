import { format, parseISO, isValid } from 'date-fns'

export function cn(...classes) {
  return classes.filter(Boolean).join(' ')
}

export function formatDate(iso, pattern = 'MMM d, yyyy') {
  if (!iso) return '—'
  const date = typeof iso === 'string' ? parseISO(iso) : iso
  if (!isValid(date)) return '—'
  return format(date, pattern)
}

export function peso(amount) {
  const value = Number(amount) || 0
  return new Intl.NumberFormat('en-PH', {
    style: 'currency',
    currency: 'PHP',
    minimumFractionDigits: Number.isInteger(value) ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(value)
}

export function initials(firstName = '', lastName = '') {
  return `${firstName.charAt(0)}${lastName.charAt(0)}`.toUpperCase() || '?'
}

export function fullName(person) {
  if (!person) return 'Unknown'
  return [person.first_name, person.last_name].filter(Boolean).join(' ')
}

export function normalizeEmail(email = '') {
  return email.trim().toLowerCase()
}
