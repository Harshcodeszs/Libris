import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  BookMarked,
  BookOpen,
  CheckCircle2,
  CircleDollarSign,
  Clock,
  Inbox,
  Library,
  Plus,
  ReceiptText,
  TriangleAlert,
  Users,
} from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { loadStaffDashboard } from '../../lib/dashboardRequests'
import { manilaDaysUntil, formatManilaDate } from '../../lib/borrowDates'
import { pesoFine } from '../../lib/fineMoney'
import { formatDate } from '../../lib/format'
import PageHeader from '../../components/ui/PageHeader'
import StatCard from '../../components/ui/StatCard'
import Button from '../../components/ui/Button'
import EmptyState from '../../components/ui/EmptyState'

export default function LibrarianDashboard() {
  const { user } = useAuth()
  const [stats, setStats] = useState(null)
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setStats(null)
    loadStaffDashboard(controller.signal).then((result) => {
      if (!controller.signal.aborted) setStats(result)
    })
    return () => controller.abort()
  }, [user.id, retry])
  const overdue = stats?.overdueItems
  const shown = (value) => value ?? '—'
  const money = (value) => value == null ? '—' : pesoFine(value)

  const hour = new Date().getHours()
  const greeting = hour < 12 ? 'Good Morning' : hour < 18 ? 'Good Afternoon' : 'Good Evening'

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow={formatDate(new Date(), 'EEEE, MMMM d')}
        title={`${greeting}, ${user.firstName}`}
        description="The desk at a glance: circulation, overdue loans and outstanding fines."
        actions={
          <>
            <Button as={Link} to="/books" variant="secondary">
              <Plus size={16} />
              Add a book
            </Button>
            <Button as={Link} to="/loans">
              <BookOpen size={16} />
              Issue a loan
            </Button>
          </>
        }
      />
      {!stats || Object.values(stats).some((value) => value === null) ? (
        <div role="alert" className="card flex items-center justify-between gap-3 p-4 text-sm text-ink-muted">
          <span>{stats ? 'Some dashboard data is unavailable. Unknown figures are shown as —.' : 'Loading dashboard…'}</span>
          {stats ? <Button size="sm" variant="secondary" onClick={() => setRetry((n) => n + 1)}>Retry</Button> : null}
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Catalog"
          value={shown(stats?.books)}
          hint={`${shown(stats?.available)} available · ${shown(stats?.damaged)} damaged`}
          icon={Library}
        />
        <StatCard
          label="Active loans"
          value={shown(stats?.activeLoans)}
          hint={
            stats?.pendingRequests == null ? 'Requests unavailable' : stats.pendingRequests
              ? `${stats.pendingRequests} ${stats.pendingRequests === 1 ? 'request' : 'requests'} pending`
              : `${shown(stats?.returnedTotal)} returns recorded`
          }
          icon={BookMarked}
          tone="brass"
        />
        <StatCard
          label="Overdue"
          value={shown(stats?.overdueLoans)}
          hint="Needs a follow-up at the desk"
          icon={Clock}
          tone={stats?.overdueLoans ? 'red' : 'cream'}
        />
        <StatCard
          label="Unpaid fines"
          value={money(stats?.unpaidFinesTotal)}
          hint={`${shown(stats?.unpaidFinesCount)} open charges`}
          icon={CircleDollarSign}
          tone={stats?.unpaidFinesCount ? 'red' : 'forest'}
        />
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[1.35fr_1fr]">
        <section className="card overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b border-cream-200 px-5 py-4">
            <div>
              <h2 className="section-title">Overdue shelf</h2>
              <p className="mt-0.5 text-xs text-ink-faint">
                 {shown(stats?.overdueLoans)} active {stats?.overdueLoans === 1 ? 'loan is' : 'loans are'}{' '}
                past due.
              </p>
            </div>
            <Link
              to="/loans"
              className="inline-flex items-center gap-1 text-sm font-medium text-forest-700 underline-offset-4 hover:underline"
            >
              Manage
              <ArrowRight size={14} />
            </Link>
          </div>

          {overdue?.length ? (
            <ul className="divide-y divide-cream-200">
              {overdue.map((item) => (
                <li key={item.borrow_id} className="flex items-center gap-3 px-5 py-3.5">
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
                    <Clock size={16} aria-hidden="true" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-ink">
                      {item.book?.title || 'Removed title'}
                    </p>
                    <p className="truncate text-xs text-ink-faint">
                      {item.student?.first_name} {item.student?.last_name} · due{' '}
                       {formatManilaDate(item.due_date)}
                    </p>
                  </div>
                  <div className="shrink-0 text-right">
                     <p className="text-xs font-semibold text-red-600">{-(manilaDaysUntil(item.due_date) ?? 0)} days late</p>
                  </div>
                </li>
              ))}
            </ul>
          ) : overdue ? (
            <EmptyState
              icon={CheckCircle2}
              title="Everything is on schedule"
              description="No active loan is past its due date."
            />
          ) : <p className="p-5 text-sm text-ink-muted">Overdue shelf unavailable. Retry the read.</p>}
        </section>

        <div className="space-y-3">
          {[
            {
              to: '/requests',
              icon: Inbox,
              title: 'Review borrow requests',
              body: stats?.pendingRequests == null ? 'Requests unavailable.' : stats.pendingRequests
                ? `${stats.pendingRequests} ${
                    stats.pendingRequests === 1 ? 'request is' : 'requests are'
                  } waiting for approval.`
                : 'No requests waiting right now.',
            },
            {
              to: '/books',
              icon: Library,
              title: 'Maintain the catalog',
              body: `${shown(stats?.available)} copies ready to lend.`,
            },
            {
              to: '/students',
              icon: Users,
              title: 'Look up a student',
              body: `${shown(stats?.students)} active registered borrowers.`,
            },
            {
              to: '/fines',
              icon: ReceiptText,
              title: 'Collect or waive fines',
              body: `${shown(stats?.unpaidFinesCount)} open charges worth ${money(stats?.unpaidFinesTotal)}.`,
            },
          ].map((item) => {
            const Icon = item.icon
            return (
              <Link key={item.to} to={item.to} className="card card-hover flex cursor-pointer items-start gap-3 p-4">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-cream-100 text-ink-soft ring-1 ring-inset ring-cream-200">
                  <Icon size={18} aria-hidden="true" />
                </span>
                <div>
                  <p className="text-sm font-semibold text-ink">{item.title}</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-ink-muted">{item.body}</p>
                </div>
              </Link>
            )
          })}
        </div>
      </div>

       {stats?.overdueLoans ? (
        <div className="flex items-start gap-3 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <TriangleAlert size={18} className="mt-0.5 shrink-0 text-red-600" aria-hidden="true" />
          <p>
            {stats.overdueLoans} overdue {stats.overdueLoans === 1 ? 'loan is' : 'loans are'}{' '}
             past due. Review recorded fines separately, or process the return from the borrow desk.
          </p>
        </div>
      ) : null}
    </div>
  )
}
