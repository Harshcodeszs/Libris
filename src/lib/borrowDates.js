const manila = new Intl.DateTimeFormat('en-US', {
  timeZone: 'Asia/Manila', year: 'numeric', month: '2-digit', day: '2-digit',
})
const display = new Intl.DateTimeFormat('en-US', {
  timeZone: 'Asia/Manila', year: 'numeric', month: 'short', day: 'numeric',
})

function calendarDay(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return null
  const parts = Object.fromEntries(manila.formatToParts(date).map(({ type, value: part }) => [type, part]))
  return Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day))
}

export function manilaDaysUntil(value, now = new Date()) {
  if (!value) return null
  const due = calendarDay(value)
  const today = calendarDay(now)
  return due === null || today === null ? null : Math.round((due - today) / 86400000)
}

export function formatManilaDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : display.format(date)
}

export function studentBorrowState(borrow, now = new Date()) {
  if (borrow.status === 'pending') return { key: 'pending', label: 'Awaiting approval', tone: 'warning' }
  if (borrow.status === 'rejected') return { key: 'rejected', label: 'Declined', tone: 'danger' }
  if (borrow.status === 'cancelled') return { key: 'cancelled', label: 'Cancelled', tone: 'neutral' }
  if (borrow.status === 'returned') return { key: 'returned', label: 'Returned', tone: 'neutral' }
  const days = manilaDaysUntil(borrow.due_date, now)
  if (days !== null && days < 0) return { key: 'overdue', label: 'Overdue', tone: 'danger' }
  if (days === 0) return { key: 'active', label: 'Due today', tone: 'warning' }
  if (days !== null && days <= 3) return { key: 'active', label: `Due in ${days}d`, tone: 'warning' }
  return { key: 'active', label: 'On loan', tone: 'success' }
}

export function staffBorrowState(borrow, now = new Date()) {
  const state = studentBorrowState(borrow, now)
  if (state.key === 'overdue') {
    return { ...state, label: `Overdue ${-manilaDaysUntil(borrow.due_date, now)}d` }
  }
  return state
}
