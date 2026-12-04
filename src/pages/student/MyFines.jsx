import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  Clock,
  HandCoins,
  ReceiptText,
  ShieldCheck,
  Wallet,
} from 'lucide-react'
import { listMyFines, listMyEstimates } from '../../lib/fineRequests'
import { fineDate, pesoFine } from '../../lib/fineMoney'
import { FINE_STATUS } from '../../lib/constants'
import PageHeader from '../../components/ui/PageHeader'
import Tabs from '../../components/ui/Tabs'
import Badge from '../../components/ui/Badge'
import Button from '../../components/ui/Button'
import EmptyState from '../../components/ui/EmptyState'

export default function MyFines() {
  const [tab, setTab] = useState('all')
  const [page, setPage] = useState(null)
  const [estimatePage, setEstimatePage] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [more, setMore] = useState(false)
  const [estimateMore, setEstimateMore] = useState(false)
  const [retry, setRetry] = useState(0)
  const generation = useRef(0)
  const busy = useRef(false)
  const estimateBusy = useRef(false)
  useEffect(() => {
    const request = ++generation.current
    const controller = new AbortController()
    setLoading(true)
    setError('')
    setPage(null)
    setEstimatePage(null)
    Promise.all([
      listMyFines({ status: tab === 'all' ? undefined : tab, signal: controller.signal }),
      listMyEstimates({ signal: controller.signal }),
    ]).then(([fines, estimates]) => {
      if (generation.current === request) { setPage(fines); setEstimatePage(estimates) }
    }).catch((failure) => {
      if (generation.current === request && failure.name !== 'AbortError') setError(failure.message)
    }).finally(() => { if (generation.current === request) setLoading(false) })
    return () => { generation.current++; controller.abort() }
  }, [tab, retry])
  const visible = page?.items || []
  const overdue = estimatePage?.items || []
  const counts = page?.recorded_totals || {}
  async function loadMore(estimates = false) {
    const current = estimates ? estimatePage : page
    const lock = estimates ? estimateBusy : busy
    if (!current || lock.current || current.items.length >= current.total) return
    lock.current = true
    const request = generation.current
    if (estimates) setEstimateMore(true)
    else setMore(true)
    try {
      const next = estimates
        ? await listMyEstimates({ offset: current.items.length })
        : await listMyFines({ status: tab === 'all' ? undefined : tab, offset: current.items.length })
      if (request === generation.current) {
        const update = (old) => old ? { ...next, items: [...old.items, ...next.items] } : null
        if (estimates) setEstimatePage(update)
        else setPage(update)
        setError('')
      }
    } catch (failure) {
      if (request === generation.current) setError(failure.message)
    } finally {
      lock.current = false
      if (request === generation.current) {
        if (estimates) setEstimateMore(false)
        else setMore(false)
      }
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="My fines"
        title="Fines and Payments"
        description="Recorded unpaid fines and active overdue loans block new borrowing. Staff record payments at the desk."
        actions={
          <Button as={Link} to="/loans" variant="secondary">
            <Clock size={16} />
            Review loans
          </Button>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="card p-4">
          <div className="flex items-center gap-2 text-brass-700">
            <Wallet size={16} aria-hidden="true" />
            <p className="text-[10px] font-semibold uppercase tracking-wider">Outstanding</p>
          </div>
          <p className="mt-2 font-display text-2xl font-semibold text-ink">
            {page ? pesoFine(counts.unpaid) : '—'}
          </p>
          <p className="mt-1 text-xs text-ink-faint">
            {page ? counts.unpaid_count : '—'} unpaid fines
          </p>
        </div>

        <div className="card p-4">
          <div className="flex items-center gap-2 text-forest-700">
            <ShieldCheck size={16} aria-hidden="true" />
            <p className="text-[10px] font-semibold uppercase tracking-wider">Paid</p>
          </div>
          <p className="mt-2 font-display text-2xl font-semibold text-ink">
            {page ? pesoFine(counts.paid) : '—'}
          </p>
          <p className="mt-1 text-xs text-ink-faint">
            {page ? counts.paid_count : '—'} settled payments
          </p>
        </div>

        <div className="card p-4">
          <div className="flex items-center gap-2 text-ink-faint">
            <HandCoins size={16} aria-hidden="true" />
            <p className="text-[10px] font-semibold uppercase tracking-wider">Waived</p>
          </div>
          <p className="mt-2 font-display text-2xl font-semibold text-ink">
            {page ? pesoFine(counts.waived) : '—'}
          </p>
          <p className="mt-1 text-xs text-ink-faint">
            {page ? counts.waived_count : '—'} waived charges
          </p>
        </div>

        <div className="card p-4">
          <div className="flex items-center gap-2 text-red-600">
            <AlertTriangle size={16} aria-hidden="true" />
            <p className="text-[10px] font-semibold uppercase tracking-wider">Accruing now</p>
          </div>
          <p className="mt-2 font-display text-2xl font-semibold text-ink">
            {estimatePage ? pesoFine(estimatePage.estimated_total) : '—'}
          </p>
          <p className="mt-1 text-xs text-ink-faint">
            {estimatePage?.total ?? '—'} estimated loans · as of {fineDate(estimatePage?.as_of_date)}
          </p>
        </div>
      </div>

      {overdue.length ? (
        <section className="rounded-2xl border border-red-200 bg-red-50 p-4 sm:p-5">
          <div className="flex items-start gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-white text-red-600 ring-1 ring-inset ring-red-200">
              <AlertTriangle size={17} aria-hidden="true" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-red-900">Overdue charges are still growing</p>
              <p className="mt-0.5 text-xs leading-relaxed text-red-700/80">
                 These are estimates as of {fineDate(estimatePage?.as_of_date)}, not recorded fines. Return the books to stop further accrual.
              </p>
              <ul className="mt-3 space-y-1.5">
                 {overdue.map((estimate) => (
                     <li
                       key={estimate.borrow.borrow_id}
                      className="flex flex-wrap items-center justify-between gap-2 text-xs"
                    >
                      <span className="font-medium text-red-900">
                         {estimate.book?.title || 'Removed title'}
                      </span>
                      <span className="text-red-700">
                         {estimate.days_late} days late · est. {pesoFine(estimate.estimated_amount)}
                      </span>
                    </li>
                 ))}
              </ul>
            </div>
          </div>
        </section>
      ) : null}
      <p className="text-xs text-ink-muted">Estimates omit active loans with any existing recorded Overdue fine, even one paid or waived. This does not change borrowing restrictions.</p>
      {loading ? <p role="status">Loading fines and estimates…</p> : null}
      {error ? <p role="alert">Could not load fine information: {error}{' '}<Button size="sm" variant="secondary" onClick={() => setRetry((n) => n + 1)}>Retry reads</Button></p> : null}
      {estimatePage && overdue.length < estimatePage.total ? <Button variant="secondary" loading={estimateMore} onClick={() => loadMore(true)}>Load more estimates</Button> : null}

      <div className="card overflow-hidden">
        <Tabs
          className="px-4 pt-1"
          value={tab}
          onChange={setTab}
          items={[
            { key: 'all', label: 'All', count: page ? counts.unpaid_count + counts.paid_count + counts.waived_count : undefined },
            { key: 'unpaid', label: 'Unpaid', count: counts.unpaid_count },
            { key: 'paid', label: 'Paid', count: counts.paid_count },
            { key: 'waived', label: 'Waived', count: counts.waived_count },
          ]}
        />

        {page ? <p className="px-4 py-2 text-xs text-ink-faint">{visible.length} of {page.total} matching recorded fines loaded.</p> : null}
        {visible.length ? (
          <>
            <div className="hidden md:block">
              <table className="table-base">
                <thead>
                  <tr>
                    <th scope="col">Reason</th>
                    <th scope="col">Related book</th>
                    <th scope="col">Amount</th>
                    <th scope="col">Issued</th>
                    <th scope="col">Status</th>
                     <th scope="col">Settled on</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((fine) => (
                    <tr key={fine.fine_id}>
                      <td>
                        <div className="flex items-center gap-2">
                          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-cream-100 text-ink-muted">
                            <ReceiptText size={14} aria-hidden="true" />
                          </span>
                          <span className="font-medium text-ink">{fine.reason}</span>
                        </div>
                      </td>
                      <td>
                        {fine.book && !fine.book.is_deleted ? (
                          <Link
                            to={`/catalog/${fine.book.book_id}`}
                            className="max-w-[18rem] truncate text-ink-soft underline-offset-4 hover:text-forest-800 hover:underline"
                          >
                            {fine.book.title}
                          </Link>
                        ) : (
                          <span className="text-ink-faint">{fine.book?.title || 'Library charge'}</span>
                        )}
                      </td>
                      <td className="whitespace-nowrap font-semibold text-ink">{pesoFine(fine.amount)}</td>
                      <td className="whitespace-nowrap text-xs">{fineDate(fine.issued_date)}</td>
                      <td>
                        <Badge
                          tone={
                            fine.status === 'paid'
                              ? 'success'
                              : fine.status === 'waived'
                                ? 'neutral'
                                : 'warning'
                          }
                        >
                          {fine.status}
                        </Badge>
                      </td>
                      <td className="whitespace-nowrap text-xs">
                        {fineDate(fine.paid_date || fine.waived_date)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <ul className="divide-y divide-cream-200 md:hidden">
              {visible.map((fine) => (
                <li key={fine.fine_id} className="p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-cream-100 text-ink-muted">
                        <ReceiptText size={15} aria-hidden="true" />
                      </span>
                      <div>
                        <p className="text-sm font-semibold text-ink">{fine.reason}</p>
                        <p className="text-[11px] text-ink-faint">
                           Issued {fineDate(fine.issued_date)}
                        </p>
                      </div>
                    </div>
                    <Badge
                      tone={
                        fine.status === 'paid'
                          ? 'success'
                          : fine.status === 'waived'
                            ? 'neutral'
                            : 'warning'
                      }
                    >
                      {fine.status}
                    </Badge>
                  </div>

                  <div className="mt-3 flex items-end justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-[10px] uppercase tracking-wider text-ink-faint">Book</p>
                      <p className="truncate text-xs text-ink-soft">
                        {fine.book?.title || 'Library charge'}
                      </p>
                    </div>
                     <p className="font-display text-xl font-semibold text-ink">{pesoFine(fine.amount)}</p>
                  </div>
                </li>
              ))}
            </ul>
          </>
        ) : !loading && !error && page ? (
          <EmptyState
            icon={ReceiptText}
            title={tab === 'unpaid' ? 'No unpaid fines' : 'Nothing here'}
            description={
              tab === 'unpaid'
                ? 'Your account is clear. Return books on time to keep it that way.'
                : `You have no ${tab === 'all' ? '' : `${tab} `}fines on record.`
            }
          />
        ) : null}
      </div>
      {page && visible.length < page.total ? <Button variant="secondary" loading={more} onClick={() => loadMore()}>Load more recorded fines</Button> : null}

      <div className="flex items-start gap-3 rounded-2xl border border-cream-300 bg-cream-50 p-4 text-sm text-ink-muted">
        <HandCoins size={18} className="mt-0.5 shrink-0 text-brass-600" aria-hidden="true" />
        <p>
          Payments and waivers are handled by library staff. Once a librarian marks a fine as paid,
          the balance here updates automatically and borrowing is unblocked.
        </p>
      </div>
    </div>
  )
}
