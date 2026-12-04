import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  BookMarked,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  Clock,
  Inbox,
  Library,
  ReceiptText,
  ShieldCheck,
  TriangleAlert,
} from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { loadStudentDashboard } from '../../lib/dashboardRequests'
import { manilaDaysUntil, formatManilaDate } from '../../lib/borrowDates'
import { pesoFine } from '../../lib/fineMoney'
import { formatDate } from '../../lib/format'
import PageHeader from '../../components/ui/PageHeader'
import StatCard from '../../components/ui/StatCard'
import Badge, { statusTone } from '../../components/ui/Badge'
import Button from '../../components/ui/Button'
import EmptyState from '../../components/ui/EmptyState'
import BookCover from '../../components/books/BookCover'

function borrowStatus(borrow) {
  const days = manilaDaysUntil(borrow.due_date)
  if (days === null) return { label: 'Due date unavailable', tone: 'neutral' }
  if (days < 0) return { label: `Overdue ${-days}d`, tone: 'danger' }
  if (days === 0) return { label: 'Due today', tone: 'warning' }
  if (days <= 3) return { label: `Due in ${days}d`, tone: 'warning' }
  return { label: `Due in ${days}d`, tone: 'success' }
}

export default function StudentDashboard() {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setData(null)
    loadStudentDashboard(controller.signal).then((result) => {
      if (!controller.signal.aborted) setData(result)
    })
    return () => controller.abort()
  }, [user.id, retry])
  const active = data?.active
  const pending = data?.pending
  const overdue = active?.filter((borrow) => manilaDaysUntil(borrow.due_date) < 0)
  const dueSoon = active?.filter((borrow) => {
    const days = manilaDaysUntil(borrow.due_date)
    return days !== null && days >= 0 && days <= 3
  })
  const activeWithBooks = active?.map((borrow) => ({ ...borrow, statusLabel: borrowStatus(borrow) }))
  const busyIds = new Set([...(active || []), ...(pending || [])].map((borrow) => borrow.book_id))
  const suggestions = data?.suggestions?.filter((book) => !busyIds.has(book.book_id)).slice(0, 3)
  const estimates = new Map(data?.estimates?.map((item) => [item.borrow.borrow_id, item]) || [])

  const hour = new Date().getHours()
  const greeting = hour < 12 ? 'Good Morning' : hour < 18 ? 'Good Afternoon' : 'Good Evening'
  const unknown = '—'

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow={formatDate(new Date(), 'EEEE, MMMM d')}
        title={`${greeting}, ${user.firstName}`}
        description="Here is what is on your shelf, what is due, and anything waiting at the desk."
        actions={
          <Button as={Link} to="/catalog">
            <Library size={16} />
            Browse the catalog
          </Button>
        }
      />
      {!data || Object.values(data).some((value) => value === null) ? (
        <div role="alert" className="card flex items-center justify-between gap-3 p-4 text-sm text-ink-muted">
          <span>{data ? 'Some dashboard data is unavailable. Unknown figures are shown as —.' : 'Loading dashboard…'}</span>
          {data ? <Button size="sm" variant="secondary" onClick={() => setRetry((n) => n + 1)}>Retry</Button> : null}
        </div>
      ) : null}

      {overdue?.length > 0 ? (
        <div className="flex flex-col gap-3 rounded-2xl border border-red-200 bg-red-50 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-white text-red-600 ring-1 ring-inset ring-red-200">
              <TriangleAlert size={17} aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-semibold text-red-800">
                {overdue.length} overdue {overdue.length === 1 ? 'loan' : 'loans'}
              </p>
              <p className="text-xs leading-relaxed text-red-700/80">
                Review your loans and recorded fines. Return the book at the desk to stop further overdue days.
              </p>
            </div>
          </div>
          <Button as={Link} to="/loans" variant="secondary" size="sm">
            Review loans
          </Button>
        </div>
      ) : null}

      {pending?.length > 0 ? (
        <div className="flex flex-col gap-3 rounded-2xl border border-brass-200 bg-brass-50 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-white text-brass-700 ring-1 ring-inset ring-brass-200">
              <Inbox size={17} aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-semibold text-brass-900">
                {pending.length} borrow{' '}
                {pending.length === 1 ? 'request is' : 'requests are'} waiting for approval
              </p>
              <p className="text-xs leading-relaxed text-brass-800/80">
                The copy is not marked borrowed until a librarian approves it.
              </p>
            </div>
          </div>
          <Button as={Link} to="/loans" variant="secondary" size="sm">
            View requests
          </Button>
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Active loans"
          value={active && data.maxLoan != null ? `${active.length} / ${data.maxLoan}` : unknown}
          hint={
            pending?.length
              ? `${pending.length} ${pending.length === 1 ? 'request' : 'requests'} awaiting approval`
              : active && data.maxLoan != null && active.length >= data.maxLoan
                ? 'At your borrowing limit'
                : 'Books currently with you'
          }
          icon={BookMarked}
        />
        <StatCard
          label="Due soon"
          value={dueSoon?.length ?? unknown}
          hint="Due within the next three days"
          icon={CalendarClock}
          tone="brass"
        />
        <StatCard
          label="Overdue"
          value={overdue?.length ?? unknown}
          hint="Active loans past due"
          icon={Clock}
          tone={overdue?.length ? 'red' : 'cream'}
        />
        <StatCard
          label="Unpaid fines"
          value={data?.unpaidFinesTotal == null ? unknown : pesoFine(data.unpaidFinesTotal)}
          hint={data?.unpaidFinesCount == null ? 'Recorded total unavailable' : `${data.unpaidFinesCount} open ${data.unpaidFinesCount === 1 ? 'fine' : 'fines'}`}
          icon={ReceiptText}
          tone={data?.unpaidFinesCount ? 'red' : 'forest'}
        />
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[1.4fr_0.8fr]">
        <section className="card overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b border-cream-200 px-5 py-4">
            <div>
              <h2 className="section-title">Your current loans</h2>
              <p className="mt-0.5 text-xs text-ink-faint">Due dates are 14 days from checkout.</p>
            </div>
            <Link
              to="/loans"
              className="inline-flex items-center gap-1 text-sm font-medium text-forest-700 underline-offset-4 hover:underline"
            >
              See all
              <ArrowRight size={14} />
            </Link>
          </div>

          {activeWithBooks?.length ? (
            <ul className="divide-y divide-cream-200">
              {activeWithBooks.slice(0, 4).map((borrow) => (
                <li key={borrow.borrow_id} className="flex gap-3 px-5 py-4 sm:gap-4">
                  <BookCover book={borrow.book} className="h-24 w-[68px]" />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <Link
                          to={`/catalog/${borrow.book_id}`}
                          className="block truncate font-medium text-ink underline-offset-4 hover:text-forest-800 hover:underline"
                        >
                          {borrow.book?.title || 'Removed title'}
                        </Link>
                        <p className="truncate text-xs text-ink-faint">
                          {borrow.book?.author || 'Unknown author'}
                        </p>
                      </div>
                      <Badge tone={borrow.statusLabel.tone}>{borrow.statusLabel.label}</Badge>
                    </div>

                    <div className="mt-3">
                      <div className="flex items-center justify-between text-[11px] text-ink-faint">
                        <span>Borrowed {formatManilaDate(borrow.borrow_date)}</span>
                        <span>Due {formatManilaDate(borrow.due_date)}</span>
                      </div>
                      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-cream-200">
                        <div
                          className={
                            manilaDaysUntil(borrow.due_date) < 0
                              ? 'h-full rounded-full bg-red-500'
                              : manilaDaysUntil(borrow.due_date) <= 3
                                ? 'h-full rounded-full bg-brass-500'
                                : 'h-full rounded-full bg-forest-600'
                          }
                          style={{
                            width: `${
                              manilaDaysUntil(borrow.due_date) < 0
                                ? 100
                                : Math.min(
                                    100,
                                    Math.max(
                                      6,
                                      ((14 - Math.max(0, manilaDaysUntil(borrow.due_date) ?? 14)) / 14) *
                                        100,
                                    ),
                                  )
                            }%`,
                          }}
                        />
                      </div>
                    </div>

                    {estimates.has(borrow.borrow_id) ? (
                      <p className="mt-2 text-[11px] font-medium text-red-600">
                        Estimated fine: {pesoFine(estimates.get(borrow.borrow_id).estimated_amount)} so far
                      </p>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          ) : activeWithBooks ? (
            <EmptyState
              icon={BookOpen}
              title="No books on loan"
              description="Your shelf is clear. Browse the catalog and borrow your next read."
              action={
                <Button as={Link} to="/catalog" size="sm">
                  Find a book
                </Button>
              }
            />
          ) : <p className="p-5 text-sm text-ink-muted">Current loans unavailable. Retry the read.</p>}
        </section>

        <section className="card overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b border-cream-200 px-5 py-4">
            <div>
              <h2 className="section-title">Available now</h2>
              <p className="mt-0.5 text-xs text-ink-faint">Available to borrow now.</p>
            </div>
            <Link
              to="/catalog"
              className="inline-flex items-center gap-1 text-xs font-medium text-forest-700 underline-offset-4 hover:underline"
            >
              See all
              <ArrowRight size={13} />
            </Link>
          </div>

          {suggestions?.length ? (
            <ul className="divide-y divide-cream-200">
              {suggestions.map((book) => (
                <li key={book.book_id}>
                  <Link
                    to={`/catalog/${book.book_id}`}
                    className="flex cursor-pointer gap-3 p-4 transition-colors hover:bg-cream-50"
                  >
                    <BookCover book={book} className="h-24 w-[68px]" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-[10px] font-semibold uppercase tracking-wider text-brass-700">
                          {book.category}
                        </span>
                        <Badge tone={statusTone(book.status)}>{book.status}</Badge>
                      </div>
                      <h3 className="mt-1 line-clamp-2 font-display text-sm font-semibold leading-snug text-ink">
                        {book.title}
                      </h3>
                      <p className="mt-0.5 truncate text-xs text-ink-faint">{book.author}</p>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          ) : suggestions ? (
            <EmptyState
              icon={Library}
              title="Everything is checked out"
              description="No copies are free right now. Check back after a return."
            />
          ) : <p className="p-5 text-sm text-ink-muted">Catalog suggestions unavailable. Retry the read.</p>}
        </section>
      </div>
    </div>
  )
}
