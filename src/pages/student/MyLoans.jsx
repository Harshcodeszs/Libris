import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { BookMarked, BookOpen, CalendarClock, Clock, Inbox, ReceiptText } from 'lucide-react'
import { useToast } from '../../context/ToastContext'
import { cancelBorrow, listMyBorrows } from '../../lib/borrowRequests'
import { findLoanEstimate, findLoanFines } from '../../lib/fineRequests'
import { fineDate, pesoFine } from '../../lib/fineMoney'
import { formatManilaDate, studentBorrowState } from '../../lib/borrowDates'
import { BORROW_STATUS } from '../../lib/constants'
import PageHeader from '../../components/ui/PageHeader'
import Tabs from '../../components/ui/Tabs'
import Badge from '../../components/ui/Badge'
import Button from '../../components/ui/Button'
import EmptyState from '../../components/ui/EmptyState'
import ConfirmDialog from '../../components/ui/ConfirmDialog'
import BookCover from '../../components/books/BookCover'

export default function MyLoans() {
  const { notify } = useToast()
  const [retry, setRetry] = useState(0)
  const [page, setPage] = useState(null)
  const [loading, setLoading] = useState(true)
  const [moreLoading, setMoreLoading] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [writeNotice, setWriteNotice] = useState('')
  const generation = useRef(0)
  const moreController = useRef(null)
  const writing = useRef(false)
  const [tab, setTab] = useState('all')
  const [cancelTarget, setCancelTarget] = useState(null)
  const [cancelling, setCancelling] = useState(false)
  const [fineTarget, setFineTarget] = useState(null)
  const [fineDetail, setFineDetail] = useState(null)
  const [fineError, setFineError] = useState('')
  const [fineLoading, setFineLoading] = useState(false)
  const fineController = useRef(null)
  const fineGeneration = useRef(0)

  function closeFine() {
    fineGeneration.current++
    fineController.current?.abort()
    fineController.current = null
    setFineTarget(null)
    setFineDetail(null)
    setFineError('')
  }

  async function inspectFine(row) {
    fineGeneration.current++
    fineController.current?.abort()
    const request = fineGeneration.current
    const controller = new AbortController()
    fineController.current = controller
    setFineTarget(row)
    setFineDetail(null)
    setFineError('')
    setFineLoading(true)
    try {
      const [fines, estimate] = await Promise.all([
        findLoanFines(row.borrow_id, { signal: controller.signal }),
        row.status === BORROW_STATUS.ACTIVE
          ? findLoanEstimate(row.borrow_id, { signal: controller.signal }) : Promise.resolve(null),
      ])
      if (request === fineGeneration.current && !controller.signal.aborted) {
        setFineDetail({ fines, estimate })
      }
    } catch (failure) {
      if (request === fineGeneration.current && failure.name !== 'AbortError') setFineError(failure.message)
    } finally {
      if (request === fineGeneration.current) setFineLoading(false)
    }
  }

  useEffect(() => () => { fineGeneration.current++; fineController.current?.abort() }, [])

  useEffect(() => {
    const request = ++generation.current
    const controller = new AbortController()
    setLoading(true)
    setLoadError('')
    listMyBorrows({ signal: controller.signal }).then((result) => {
      if (generation.current === request) { setPage(result); setWriteNotice('') }
    }).catch((failure) => {
      if (generation.current === request && failure.name !== 'AbortError') setLoadError(failure.message)
    }).finally(() => { if (generation.current === request) setLoading(false) })
    return () => { generation.current++; controller.abort(); moreController.current?.abort() }
  }, [retry])

  const rows = page?.items.map((row) => ({ ...row, state: studentBorrowState(row) })) || []
  const pending = rows.filter((row) => row.status === BORROW_STATUS.PENDING)
  const loans = rows.filter((row) => row.status !== BORROW_STATUS.PENDING)

  const counts = {
    all: loans.length,
    active: loans.filter((row) => row.status === BORROW_STATUS.ACTIVE).length,
    overdue: loans.filter((row) => row.state.key === 'overdue').length,
    returned: loans.filter((row) => row.status === BORROW_STATUS.RETURNED).length,
  }

  const visible = loans.filter((row) => {
    if (tab === 'all') return true
    if (tab === 'active') return row.status === BORROW_STATUS.ACTIVE
    if (tab === 'overdue') return row.state.key === 'overdue'
    return row.status === BORROW_STATUS.RETURNED
  })

  function refresh() {
    generation.current++
    moreController.current?.abort()
    moreController.current = null
    setPage(null)
    setMoreLoading(false)
    setRetry((value) => value + 1)
  }

  async function loadMore() {
    if (!page || moreController.current || page.items.length >= page.total) return
    const controller = new AbortController()
    const request = generation.current
    moreController.current = controller
    setMoreLoading(true)
    try {
      const next = await listMyBorrows({ offset: page.items.length, signal: controller.signal })
      if (request === generation.current && !controller.signal.aborted) {
        setPage((previous) => previous ? { ...previous, items: [...previous.items, ...next.items], total: next.total } : null)
      }
    } catch (failure) {
      if (request === generation.current && failure.name !== 'AbortError') setLoadError(failure.message)
    } finally {
      if (moreController.current === controller) moreController.current = null
      if (request === generation.current) setMoreLoading(false)
    }
  }

  const handleCancelRequest = async () => {
    if (!cancelTarget || writing.current) return
    writing.current = true
    setCancelling(true)
    try {
      await cancelBorrow(cancelTarget.borrow_id)
      notify('Borrow request cancelled.', 'info')
      setCancelTarget(null)
      setWriteNotice('Request cancelled. Refreshing history; a failed refresh can be retried without cancelling again.')
      refresh()
    } catch (error) {
      notify(error.message, 'error')
      if (error.status === 0) {
        setCancelTarget(null)
        setWriteNotice('The cancellation outcome is uncertain. Refresh your history before taking another action.')
        refresh()
      }
    } finally {
      writing.current = false
      setCancelling(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="My loans"
        title="Borrowing History"
        description="Track pending requests, current due dates, and returned, declined or cancelled history."
        actions={
          <Button as={Link} to="/catalog">
            <BookOpen size={16} />
            Request another book
          </Button>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
           ['Loaded on loan', page ? counts.active : '—', BookMarked, 'forest'],
           ['Loaded pending requests', page ? pending.length : '—', Inbox, 'brass'],
           ['Loaded overdue', page ? counts.overdue : '—', Clock, counts.overdue ? 'red' : 'cream'],
           ['Loaded returned', page ? counts.returned : '—', CalendarClock, 'brass'],
        ].map(([label, value, Icon, tone]) => (
          <div key={label} className="card flex items-center gap-4 p-4">
            <span
              className={
                tone === 'red'
                  ? 'flex h-10 w-10 items-center justify-center rounded-xl bg-red-50 text-red-600 ring-1 ring-inset ring-red-100'
                  : tone === 'brass'
                    ? 'flex h-10 w-10 items-center justify-center rounded-xl bg-brass-50 text-brass-700 ring-1 ring-inset ring-brass-100'
                    : 'flex h-10 w-10 items-center justify-center rounded-xl bg-forest-50 text-forest-700 ring-1 ring-inset ring-forest-100'
              }
            >
              <Icon size={18} aria-hidden="true" />
            </span>
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
                {label}
              </p>
              <p className="font-display text-2xl font-semibold text-ink">{value}</p>
            </div>
          </div>
        ))}
      </div>

      <p className="text-xs text-ink-faint" aria-live="polite">
        {loading ? 'Loading borrowing history…' : `${rows.length} of ${page?.total ?? 0} borrowing records loaded.`}
      </p>
      {loadError ? <p role="alert" className="card p-4 text-sm text-red-700">
        Could not load borrowing history: {loadError}{' '}
        <Button size="sm" variant="secondary" onClick={refresh}>Retry history load</Button>
      </p> : null}
      {writeNotice && loadError ? <p role="status">{writeNotice}</p> : null}
      {pending.length ? (
        <section className="card overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b border-cream-200 px-5 py-4">
            <div>
              <h2 className="section-title">Pending requests</h2>
              <p className="mt-0.5 text-xs text-ink-faint">
                Waiting for a librarian to approve these copies.
              </p>
            </div>
            <Badge tone="warning">{pending.length} waiting</Badge>
          </div>

          <ul className="divide-y divide-cream-200">
            {pending.map((row) => (
              <li key={row.borrow_id} className="flex gap-3 p-4 sm:gap-4">
                <BookCover book={row.book} className="h-24 w-[68px]" />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      {row.book && !row.book.is_deleted ? (
                        <Link
                          to={`/catalog/${row.book.book_id}`}
                          className="block truncate font-medium text-ink underline-offset-4 hover:text-forest-800 hover:underline"
                        >
                          {row.book.title}
                        </Link>
                      ) : (
                        <span className="text-ink-muted">{row.book?.title || 'Removed title'} (removed)</span>
                      )}
                      <p className="truncate text-xs text-ink-faint">{row.book?.author || '—'}</p>
                    </div>
                    <Badge tone="warning">Awaiting approval</Badge>
                  </div>

                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                    <p className="text-[11px] text-ink-muted">
                      Requested {formatManilaDate(row.request_date)} · the 14-day loan
                      starts after approval.
                    </p>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setCancelTarget(row)}
                    >
                      Cancel request
                    </Button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <div className="card overflow-hidden">
        <Tabs
          className="px-4 pt-1"
          value={tab}
          onChange={setTab}
           items={[
            { key: 'all', label: 'All', count: counts.all },
            { key: 'active', label: 'On loan', count: counts.active },
            { key: 'overdue', label: 'Overdue', count: counts.overdue },
            { key: 'returned', label: 'Returned', count: counts.returned },
          ]}
        />

         {visible.length ? (
          <>
            <div className="hidden md:block">
              <table className="table-base">
                <thead>
                  <tr>
                    <th scope="col">Book</th>
                    <th scope="col">Borrowed</th>
                    <th scope="col">Due</th>
                    <th scope="col">Status</th>
                    <th scope="col">Fine</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((row) => (
                    <tr key={row.borrow_id}>
                      <td>
                        <div className="flex items-center gap-3">
                          <BookCover book={row.book} className="h-14 w-10" />
                          <div className="min-w-0">
                            {row.book && !row.book.is_deleted ? (
                              <Link
                                to={`/catalog/${row.book.book_id}`}
                                className="block max-w-[22rem] truncate font-medium text-ink underline-offset-4 hover:text-forest-800 hover:underline"
                              >
                                {row.book.title}
                              </Link>
                            ) : (
                              <span className="text-ink-muted">{row.book?.title || 'Removed title'} (removed)</span>
                            )}
                            <p className="truncate text-xs text-ink-faint">
                              {row.book?.author || '—'}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="whitespace-nowrap text-xs">
            {row.state.key === 'rejected' || row.state.key === 'cancelled' ? 'Requested ' : ''}
                         {formatManilaDate(row.state.key === 'rejected' || row.state.key === 'cancelled'
                           ? row.request_date : row.borrow_date)}
                      </td>
                      <td className="whitespace-nowrap text-xs">
                        <span className={row.state.key === 'overdue' ? 'font-semibold text-red-600' : ''}>
                           {formatManilaDate(row.due_date)}
                        </span>
                        {row.return_date ? (
                          <span className="block text-[11px] text-ink-faint">
                             Returned {formatManilaDate(row.return_date)}
                          </span>
                        ) : null}
                      </td>
                      <td>
                        <Badge tone={row.state.tone}>{row.state.label}</Badge>
                      </td>
                      <td className="whitespace-nowrap text-xs">
                          {row.status === BORROW_STATUS.ACTIVE || row.status === BORROW_STATUS.RETURNED
                            ? <Button size="sm" variant="secondary" onClick={() => inspectFine(row)}>View fine details</Button>
                            : <span className="text-ink-faint">—</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <ul className="divide-y divide-cream-200 md:hidden">
              {visible.map((row) => (
                <li key={row.borrow_id} className="flex gap-3 p-4">
                  <BookCover book={row.book} className="h-24 w-[68px]" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                         {row.book && !row.book.is_deleted ? (
                          <Link
                            to={`/catalog/${row.book.book_id}`}
                            className="block truncate font-medium text-ink underline-offset-4 hover:underline"
                          >
                            {row.book.title}
                          </Link>
                        ) : (
                           <span className="text-ink-muted">{row.book?.title || 'Removed title'} (removed)</span>
                        )}
                        <p className="truncate text-xs text-ink-faint">{row.book?.author || '—'}</p>
                      </div>
                      <Badge tone={row.state.tone}>{row.state.label}</Badge>
                    </div>

                    <dl className="mt-2 grid grid-cols-2 gap-1 text-[11px] text-ink-muted">
                      <div>
                        <dt className="text-ink-faint">
                           {row.state.key === 'rejected' || row.state.key === 'cancelled' ? 'Requested' : 'Borrowed'}
                        </dt>
                        <dd>
                           {formatManilaDate(row.state.key === 'rejected' || row.state.key === 'cancelled'
                             ? row.request_date : row.borrow_date)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-ink-faint">Due</dt>
                        <dd className={row.state.key === 'overdue' ? 'font-semibold text-red-600' : ''}>
                           {formatManilaDate(row.due_date)}
                        </dd>
                      </div>
                    </dl>

                      {(row.status === BORROW_STATUS.ACTIVE || row.status === BORROW_STATUS.RETURNED)
                        ? <Button className="mt-2" size="sm" variant="secondary"
                          onClick={() => inspectFine(row)}>View fine details</Button> : null}
                  </div>
                </li>
              ))}
            </ul>
          </>
         ) : !loading && !loadError ? (
          <EmptyState
            icon={tab === 'returned' ? BookOpen : BookMarked}
            title={
              tab === 'all'
                ? 'No loans yet'
                : tab === 'overdue'
                  ? 'Nothing overdue'
                  : tab === 'returned'
                    ? 'No returned loans'
                    : 'No active loans'
            }
            description={
              tab === 'overdue'
                ? 'You are all caught up. Keep returning books on time.'
                : 'Request a title from the catalog and it will appear here once a librarian approves it.'
            }
            action={
              tab !== 'overdue' ? (
                <Button as={Link} to="/catalog" size="sm">
                  Browse the catalog
                </Button>
              ) : null
            }
          />
         ) : null}
      </div>
      {page && page.items.length < page.total ? (
        <div className="flex justify-center"><Button variant="secondary" onClick={loadMore} loading={moreLoading}>Load more history</Button></div>
      ) : null}

      <div className="flex items-start gap-3 rounded-2xl border border-cream-300 bg-cream-50 p-4 text-sm text-ink-muted">
        <ReceiptText size={18} className="mt-0.5 shrink-0 text-brass-600" aria-hidden="true" />
        <p>
          Overdue fines are assessed by the backend on return. Recorded fines and unrecorded estimates are separate; review the full history on the fines page.
        </p>
      </div>

      {fineTarget ? <section className="card p-4" aria-label={`Fine details for loan ${fineTarget.borrow_id}`}>
        <div className="flex items-center justify-between gap-3">
          <h2 className="section-title">Fine details · {fineTarget.book?.title || 'Removed title'}</h2>
          <Button size="sm" variant="secondary" onClick={closeFine}>Close</Button>
        </div>
        {fineLoading ? <p role="status">Loading all matching fine records and estimates…</p> : null}
        {fineError ? <p role="alert">Could not complete the loan fine lookup: {fineError}{' '}
          <Button size="sm" variant="secondary" onClick={() => inspectFine(fineTarget)}>Retry lookup</Button>
        </p> : null}
        {fineDetail ? <>
          <h3 className="mt-4 font-semibold">Recorded fines</h3>
          {fineDetail.fines.length ? <ul className="divide-y divide-cream-200">
            {fineDetail.fines.map((fine) => <li key={fine.fine_id} className="py-2 text-sm">
              {fine.reason} · {pesoFine(fine.amount)} · {fine.status} · issued {fineDate(fine.issued_date)}
            </li>)}
          </ul> : <p className="text-sm text-ink-muted">No recorded fine for this loan.</p>}
          {fineTarget.status === BORROW_STATUS.ACTIVE ? <p className="mt-3 text-sm">
            {fineDetail.estimate
              ? `Unrecorded estimate as of ${fineDate(fineDetail.estimate.as_of_date)}: ${pesoFine(fineDetail.estimate.estimated_amount)} (${fineDetail.estimate.days_late} days late).`
              : 'No accruing estimate returned for this loan. A recorded Overdue fine, even paid or waived, excludes a loan from estimates.'}
          </p> : null}
        </> : null}
      </section> : null}

      <ConfirmDialog
        open={Boolean(cancelTarget)}
        onClose={() => !cancelling && setCancelTarget(null)}
        onConfirm={handleCancelRequest}
        loading={cancelling}
        tone="danger"
        title="Cancel this request?"
        description={
          cancelTarget
            ? `“${cancelTarget.book?.title || 'This title'}” will be removed from the desk queue. You can request it again later.`
            : ''
        }
        confirmLabel="Cancel request"
      />
    </div>
  )
}
