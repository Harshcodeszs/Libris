import { useEffect, useRef, useState } from 'react'
import {
  CheckCircle2,
  Clock,
  Inbox,
  Library,
  SearchX,
  Users,
  XCircle,
} from 'lucide-react'
import { useToast } from '../../context/ToastContext'
import { approveBorrow, listStaffBorrows, rejectBorrow } from '../../lib/borrowRequests'
import { listBooks } from '../../lib/bookRequests'
import { BORROW_STATUS, BOOK_STATUS } from '../../lib/constants'
import { formatManilaDate } from '../../lib/borrowDates'
import { fullName } from '../../lib/format'
import PageHeader from '../../components/ui/PageHeader'
import Button from '../../components/ui/Button'
import Badge from '../../components/ui/Badge'
import Avatar from '../../components/ui/Avatar'
import Tabs from '../../components/ui/Tabs'
import SearchInput from '../../components/ui/SearchInput'
import EmptyState from '../../components/ui/EmptyState'
import ConfirmDialog from '../../components/ui/ConfirmDialog'
import BookCover from '../../components/books/BookCover'

function requestStatusLabel(borrow) {
  const status = borrow.status
  if (status === BORROW_STATUS.REJECTED) return { label: 'Declined', tone: 'danger' }
  if (status === BORROW_STATUS.CANCELLED) return { label: 'Cancelled', tone: 'neutral' }
  return { label: 'Pending', tone: 'warning' }
}

export default function ManageRequests() {
  const { notify } = useToast()
  const [retry, setRetry] = useState(0)
  const [pages, setPages] = useState(null)
  const [availableCount, setAvailableCount] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [moreLoading, setMoreLoading] = useState('')
  const [writeNotice, setWriteNotice] = useState('')
  const generation = useRef(0)
  const moreController = useRef(null)
  const writing = useRef(false)
  const [tab, setTab] = useState('pending')
  const [query, setQuery] = useState('')
  const [action, setAction] = useState(null)
  const [working, setWorking] = useState(false)

  const search = query.trim().slice(0, 100)
  useEffect(() => {
    const request = ++generation.current
    const controller = new AbortController()
    setLoading(true)
    setLoadError('')
    Promise.all([
      ...['pending', 'rejected', 'cancelled'].map((status) => listStaffBorrows({ status, q: search, signal: controller.signal })),
      listBooks({ status: BOOK_STATUS.AVAILABLE, limit: 1, signal: controller.signal }),
    ]).then(([pending, rejected, cancelled, books]) => {
      if (generation.current !== request) return
      setPages({ pending, rejected, cancelled, search })
      setAvailableCount(books.total)
      setWriteNotice('')
    }).catch((failure) => {
      if (generation.current === request && failure.name !== 'AbortError') setLoadError(failure.message)
    }).finally(() => { if (generation.current === request) setLoading(false) })
    return () => { generation.current++; controller.abort(); moreController.current?.abort() }
  }, [search, retry])

  const current = pages?.search === search ? pages : null
  const pending = (current?.pending.items || []).map((row) => ({ ...row, requestState: requestStatusLabel(row) }))
  const reviewed = [...(current?.rejected.items || []), ...(current?.cancelled.items || [])]
    .sort((a, b) => b.request_date.localeCompare(a.request_date) || b.borrow_id - a.borrow_id)
    .map((row) => ({ ...row, requestState: requestStatusLabel(row) }))
  const waitingStudents = new Set(pending.map((row) => row.student_id)).size
  const counts = { pending: current?.pending.total || 0, reviewed: (current?.rejected.total || 0) + (current?.cancelled.total || 0) }
  const visible = tab === 'pending' ? pending : reviewed

  function refresh() {
    generation.current++
    moreController.current?.abort()
    moreController.current = null
    setPages(null)
    setLoading(true)
    setRetry((n) => n + 1)
  }

  function changeSearch(value) {
    if (value.trim().slice(0, 100) !== search) {
      generation.current++
      moreController.current?.abort()
      moreController.current = null
      setPages(null)
      setLoading(true)
      setLoadError('')
    }
    setQuery(value)
  }

  async function loadMore(status) {
    const page = current?.[status]
    if (!page || page.items.length >= page.total || moreController.current) return
    const controller = new AbortController()
    const request = generation.current
    moreController.current = controller
    setMoreLoading(status)
    try {
      const next = await listStaffBorrows({ status, q: search, offset: page.items.length, signal: controller.signal })
      if (generation.current === request && !controller.signal.aborted) {
        setPages((previous) => previous?.search === search ? {
          ...previous, [status]: { ...next, items: [...previous[status].items, ...next.items] },
        } : previous)
      }
    } catch (failure) {
      if (generation.current === request && failure.name !== 'AbortError') setLoadError(failure.message)
    } finally {
      if (moreController.current === controller) moreController.current = null
      if (generation.current === request) setMoreLoading('')
    }
  }

  const approve = (row) => setAction({ type: 'approve', row })
  const decline = (row) => setAction({ type: 'reject', row })

  // UPDATE Approve request operation
  const handleApproveRequest = async () => {
    if (!action || writing.current) return
    writing.current = true
    setWorking(true)
    try {
      const borrow = await approveBorrow(action.row.borrow_id)
      notify(
        `Request approved. “${action.row.book?.title || 'The copy'}” is due ${formatManilaDate(
          borrow.due_date,
        )}.`,
        'success',
      )
      setAction(null)
      setWriteNotice('Request approved; a failed refresh can be retried without approving again.')
      refresh()
    } catch (error) {
      notify(error.message, 'error')
      if (error.status === 0) {
        setAction(null)
        setWriteNotice('Approval outcome is uncertain. Refresh requests before another action.')
        refresh()
      }
    } finally {
      writing.current = false
      setWorking(false)
    }
  }

  // Update Reject request operation
  const handleRejectRequest = async () => {
    if (!action || writing.current) return
    writing.current = true
    setWorking(true)
    try {
      await rejectBorrow(action.row.borrow_id, 'Declined by the library desk.')
      notify('Request declined. The copy stays available for other students.', 'info')
      setAction(null)
      setWriteNotice('Request declined; a failed refresh can be retried without declining again.')
      refresh()
    } catch (error) {
      notify(error.message, 'error')
      if (error.status === 0) {
        setAction(null)
        setWriteNotice('Decline outcome is uncertain. Refresh requests before another action.')
        refresh()
      }
    } finally {
      writing.current = false
      setWorking(false)
    }
  }

  const handleConfirm = () => {
    if (action?.type === 'approve') handleApproveRequest()
    else if (action?.type === 'reject') handleRejectRequest()
  }

  const dialog = action
    ? {
        title:
          action.type === 'approve'
            ? `Approve “${action.row.book?.title || 'this request'}”?`
            : `Decline “${action.row.book?.title || 'this request'}”?`,
        description:
          action.type === 'approve'
             ? `${
                 action.row.student ? fullName(action.row.student) : 'The student'
               } will receive this copy for 14 days from approval. The server assigns the due date and marks the book Borrowed.`
            : `${
                action.row.student ? fullName(action.row.student) : 'The student'
              } will be notified that the request was declined. The copy stays Available.`,
        confirmLabel: action.type === 'approve' ? 'Approve request' : 'Decline request',
        tone: action.type === 'approve' ? 'primary' : 'danger',
      }
    : null

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Circulation"
        title="Borrow Requests"
        description="Review what students have asked to borrow. A copy is only marked Borrowed after you approve the request."
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
           ['Pending requests (search)', current ? counts.pending : '—', Inbox, 'text-brass-700'],
           ['Loaded students waiting', current ? waitingStudents : '—', Users, 'text-ink'],
           ['Available copies', availableCount ?? '—', Library, 'text-forest-700'],
           ['Reviewed (search)', current ? counts.reviewed : '—', XCircle, 'text-ink-muted'],
        ].map(([label, value, Icon, tone]) => (
          <div key={label} className="card flex items-center gap-3 px-4 py-3.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-cream-100 text-ink-muted">
              <Icon size={16} aria-hidden="true" />
            </span>
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
                {label}
              </p>
              <p className={`font-display text-xl font-semibold ${tone}`}>{value}</p>
            </div>
          </div>
        ))}
      </div>

      <div className="card overflow-hidden">
        <div className="border-b border-cream-200 p-4 sm:p-5">
          <Tabs
            value={tab}
            onChange={setTab}
            items={[
              { key: 'pending', label: 'Pending', count: counts.pending },
              { key: 'reviewed', label: 'Reviewed', count: counts.reviewed },
            ]}
          />
          <div className="mt-3">
            <SearchInput
              value={query}
               onChange={changeSearch}
               maxLength={100}
              placeholder="Search by student or book…"
              aria-label="Search borrow requests"
            />
          </div>
        </div>

         {loading ? <p role="status" className="p-4 text-sm text-ink-muted">Loading requests…</p> : null}
         {loadError ? <p role="alert" className="p-4 text-sm text-red-700">Could not load requests: {loadError}{' '}
           <Button size="sm" variant="secondary" onClick={refresh}>Retry requests load</Button>
         </p> : null}
         {writeNotice && loadError ? <p role="status" className="px-4 text-sm">{writeNotice}</p> : null}
         {visible.length ? (
          <>
            <div className="hidden lg:block">
              <table className="table-base">
                <thead>
                  <tr>
                    <th scope="col">Book</th>
                    <th scope="col">Student</th>
                    <th scope="col">Requested</th>
                    <th scope="col">Copy</th>
                    <th scope="col">Status</th>
                    <th scope="col" className="text-right">
                      Action
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((row) => {
                    const canApprove = row.book?.status === 'Available'
                    return (
                      <tr key={row.borrow_id}>
                        <td>
                          <div className="flex items-center gap-3">
                            <BookCover book={row.book} className="h-12 w-9" />
                            <div className="min-w-0">
                              <p className="max-w-[16rem] truncate font-medium text-ink">
                                {row.book?.title || 'Removed title'}
                              </p>
                              <p className="text-xs text-ink-faint">{row.book?.author || '—'}</p>
                            </div>
                          </div>
                        </td>
                        <td>
                          <div className="flex items-center gap-2.5">
                            <Avatar
                              firstName={row.student?.first_name}
                              lastName={row.student?.last_name}
                              role="student"
                              size="sm"
                            />
                            <div className="min-w-0">
                              <p className="truncate text-sm font-medium text-ink-soft">
                                {row.student ? fullName(row.student) : 'Former student'}
                              </p>
                              <p className="truncate text-xs text-ink-faint">
                                 {row.student?.email || '—'}
                              </p>
                            </div>
                          </div>
                        </td>
                        <td className="whitespace-nowrap text-xs">
                           {formatManilaDate(row.request_date)}
                        </td>
                        <td>
                          <Badge
                            tone={
                              !row.book
                                ? 'neutral'
                                : row.book.status === 'Available'
                                  ? 'success'
                                  : 'warning'
                            }
                          >
                            {row.book?.status || 'Removed'}
                          </Badge>
                        </td>
                        <td>
                          <Badge tone={row.requestState.tone}>{row.requestState.label}</Badge>
                          {row.requestState.label === 'Declined' && row.rejection_reason ? (
                            <p className="mt-1 max-w-[14rem] text-[11px] leading-snug text-ink-faint">
                              {row.rejection_reason}
                            </p>
                          ) : null}
                        </td>
                        <td className="text-right">
                          {tab === 'pending' ? (
                            <div className="flex justify-end gap-2">
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => decline(row)}
                              >
                                Decline
                              </Button>
                              <Button
                                size="sm"
                                onClick={() => approve(row)}
                                disabled={!canApprove}
                                title={
                                  canApprove
                                    ? undefined
                                    : 'This copy is not available right now.'
                                }
                              >
                                <CheckCircle2 size={14} />
                                Approve
                              </Button>
                            </div>
                          ) : (
                            <span className="text-xs text-ink-faint">
                               {formatManilaDate(row.rejected_date || row.cancelled_date)}
                            </span>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <ul className="divide-y divide-cream-200 lg:hidden">
              {visible.map((row) => {
                const canApprove = row.book?.status === 'Available'
                return (
                  <li key={row.borrow_id} className="flex gap-3 p-4">
                    <BookCover book={row.book} className="h-24 w-[68px]" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate font-medium text-ink">
                            {row.book?.title || 'Removed title'}
                          </p>
                          <p className="truncate text-xs text-ink-faint">
                            {row.student ? fullName(row.student) : 'Former student'}
                          </p>
                        </div>
                        <Badge tone={row.requestState.tone}>{row.requestState.label}</Badge>
                      </div>

                      <p className="mt-2 text-[11px] text-ink-muted">
                         Requested {formatManilaDate(row.request_date)} ·{' '}
                        {row.book?.status || 'Removed'}
                      </p>

                      {tab === 'pending' ? (
                        <div className="mt-2 flex flex-wrap gap-2">
                          <Button size="sm" onClick={() => approve(row)} disabled={!canApprove}>
                            <CheckCircle2 size={14} />
                            Approve
                          </Button>
                          <Button size="sm" variant="secondary" onClick={() => decline(row)}>
                            Decline
                          </Button>
                        </div>
                      ) : (
                        <p className="mt-2 text-[11px] text-ink-faint">
                           Reviewed {formatManilaDate(row.rejected_date || row.cancelled_date)}
                        </p>
                      )}
                    </div>
                  </li>
                )
              })}
            </ul>
          </>
         ) : !loading && !loadError ? (
          <EmptyState
            icon={
              query ? SearchX : tab === 'pending' ? Inbox : XCircle
            }
            title={
              query
                ? 'No requests match that search'
                : tab === 'pending'
                  ? 'No pending requests'
                  : 'Nothing reviewed yet'
            }
            description={
              query
                ? 'Try another student name or book title.'
                : tab === 'pending'
                  ? 'Student requests will appear here as soon as they are submitted.'
                  : 'Declined and cancelled requests will be listed here.'
            }
          />
         ) : null}
       </div>
       {current && (tab === 'pending' ? ['pending'] : ['rejected', 'cancelled']).map((status) =>
         current[status].items.length < current[status].total ? (
           <div key={status} className="flex justify-center">
             <Button variant="secondary" onClick={() => loadMore(status)} loading={moreLoading === status}>
               Load more {tab === 'pending' ? 'pending requests' : `${status} requests`}
             </Button>
           </div>
         ) : null)}

      <div className="flex items-start gap-3 rounded-2xl border border-cream-300 bg-cream-50 p-4 text-sm text-ink-muted">
        <Clock size={18} className="mt-0.5 shrink-0 text-forest-600" aria-hidden="true" />
        <p>
          Pending requests do not reserve a copy. If several students ask for the same book,
          approving one automatically declines the others so the shelf stays accurate.
        </p>
      </div>

      <ConfirmDialog
        open={Boolean(action)}
        onClose={() => !working && setAction(null)}
        onConfirm={handleConfirm}
        loading={working}
        tone={dialog?.tone}
        title={dialog?.title}
        description={dialog?.description}
        confirmLabel={dialog?.confirmLabel}
      />
    </div>
  )
}
