import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  BookOpen,
  CalendarPlus,
  CheckCircle2,
  Clock,
  Inbox,
  RotateCcw,
  UserRound,
} from 'lucide-react'
import { useToast } from '../../context/ToastContext'
import { issueDeskBorrow, listStaffBorrows, returnBorrow } from '../../lib/borrowRequests'
import { findLoanFines } from '../../lib/fineRequests'
import { fineDate, pesoFine } from '../../lib/fineMoney'
import { listStudents } from '../../lib/studentRequests'
import { listBooks } from '../../lib/bookRequests'
import { BORROW_STATUS, BOOK_STATUS } from '../../lib/constants'
import { formatManilaDate, manilaDaysUntil, staffBorrowState } from '../../lib/borrowDates'
import PageHeader from '../../components/ui/PageHeader'
import Button from '../../components/ui/Button'
import Badge from '../../components/ui/Badge'
import Modal from '../../components/ui/Modal'
import ConfirmDialog from '../../components/ui/ConfirmDialog'
import Select from '../../components/ui/Select'
import SearchInput from '../../components/ui/SearchInput'
import Tabs from '../../components/ui/Tabs'
import EmptyState from '../../components/ui/EmptyState'
import BookCover from '../../components/books/BookCover'

function issuedBy(row) {
  return row.librarian ? `${row.librarian.first_name} ${row.librarian.last_name}` : '—'
}

export default function ManageLoans() {
  const { notify } = useToast()
  const [retry, setRetry] = useState(0)
  const [pages, setPages] = useState(null)
  const [availableCount, setAvailableCount] = useState(null)
  const [pendingCount, setPendingCount] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [moreLoading, setMoreLoading] = useState('')
  const [writeNotice, setWriteNotice] = useState('')
  const generation = useRef(0)
  const moreController = useRef(null)
  const writing = useRef(false)
  const [tab, setTab] = useState('active')
  const [query, setQuery] = useState('')
  const [issueOpen, setIssueOpen] = useState(false)
  const [issueForm, setIssueForm] = useState({ studentId: '', bookId: '' })
  const [studentOptions, setStudentOptions] = useState(null)
  const [bookOptions, setBookOptions] = useState(null)
  const [optionError, setOptionError] = useState('')
  const [optionsLoading, setOptionsLoading] = useState(false)
  const optionsGeneration = useRef(0)
  const [formError, setFormError] = useState('')
  const [issuing, setIssuing] = useState(false)
  const [returnTarget, setReturnTarget] = useState(null)
  const [returning, setReturning] = useState(false)
  const [fineTarget, setFineTarget] = useState(null)
  const [fineDetail, setFineDetail] = useState(null)
  const [fineError, setFineError] = useState('')
  const [fineLoading, setFineLoading] = useState(false)
  const fineController = useRef(null)
  const fineGeneration = useRef(0)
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
      const fines = await findLoanFines(row.borrow_id, { staff: true, signal: controller.signal })
      if (fineGeneration.current === request && !controller.signal.aborted) setFineDetail(fines)
    } catch (failure) {
      if (fineGeneration.current === request && failure.name !== 'AbortError') setFineError(failure.message)
    } finally {
      if (fineGeneration.current === request) setFineLoading(false)
    }
  }
  function closeFine() {
    fineGeneration.current++
    fineController.current?.abort()
    setFineTarget(null)
    setFineDetail(null)
    setFineError('')
  }
  useEffect(() => () => { fineGeneration.current++; fineController.current?.abort() }, [])
  const search = query.trim().slice(0, 100)
  useEffect(() => {
    const request = ++generation.current
    const controller = new AbortController()
    setLoading(true)
    setLoadError('')
    Promise.all([
      listStaffBorrows({ q: search, status: 'active', signal: controller.signal }),
      listStaffBorrows({ q: search, status: 'returned', signal: controller.signal }),
      listStaffBorrows({ status: 'pending', limit: 1, signal: controller.signal }),
      listBooks({ status: BOOK_STATUS.AVAILABLE, limit: 1, signal: controller.signal }),
    ]).then(([active, returned, pending, available]) => {
      if (request !== generation.current) return
      setPages({ active, returned, search })
      setPendingCount(pending.total)
      setAvailableCount(available.total)
      setWriteNotice('')
    }).catch((failure) => {
      if (request === generation.current && failure.name !== 'AbortError') setLoadError(failure.message)
    }).finally(() => { if (request === generation.current) setLoading(false) })
    return () => { generation.current++; controller.abort(); moreController.current?.abort() }
  }, [search, retry])

  useEffect(() => {
    if (!issueOpen) return undefined
    const request = ++optionsGeneration.current
    const controller = new AbortController()
    setOptionsLoading(true)
    setOptionError('')
    Promise.all([
      listStudents({ signal: controller.signal }),
      listBooks({ status: BOOK_STATUS.AVAILABLE, signal: controller.signal }),
    ]).then(([students, books]) => {
      if (optionsGeneration.current === request) {
        setStudentOptions(students)
        setBookOptions(books)
      }
    }).catch((failure) => {
      if (optionsGeneration.current === request && failure.name !== 'AbortError') setOptionError(failure.message)
    }).finally(() => { if (optionsGeneration.current === request) setOptionsLoading(false) })
    return () => { optionsGeneration.current++; controller.abort() }
  }, [issueOpen, retry])

  const current = pages?.search === search ? pages : null
  const rows = [...(current?.active.items || []), ...(current?.returned.items || [])]
    .sort((a, b) => (b.borrow_date || '').localeCompare(a.borrow_date || '') || b.borrow_id - a.borrow_id)
    .map((row) => ({ ...row, loanState: staffBorrowState(row) }))

  const counts = {
    all: (current?.active.total || 0) + (current?.returned.total || 0),
    active: current?.active.total || 0,
    overdue: rows.filter((row) => row.loanState.key === 'overdue').length,
    returned: current?.returned.total || 0,
  }

  const visible = rows.filter((row) => {
    const matchesTab =
      tab === 'all'
        ? true
        : tab === 'active'
          ? row.status === BORROW_STATUS.ACTIVE
          : tab === 'overdue'
            ? row.loanState.key === 'overdue'
            : row.status === BORROW_STATUS.RETURNED
    return matchesTab
  })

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
      if (request === generation.current && !controller.signal.aborted) {
        setPages((previous) => previous?.search === search ? {
          ...previous, [status]: { ...next, items: [...previous[status].items, ...next.items] },
        } : previous)
      }
    } catch (failure) {
      if (request === generation.current && failure.name !== 'AbortError') setLoadError(failure.message)
    } finally {
      if (moreController.current === controller) moreController.current = null
      if (request === generation.current) setMoreLoading('')
    }
  }

  const openIssue = () => {
    setIssueForm({ studentId: '', bookId: '' })
    setStudentOptions(null)
    setBookOptions(null)
    setFormError('')
    setIssueOpen(true)
  }

  // Create Issue desk loan operation
  const handleIssueDeskLoan = async () => {
    if (writing.current) return
    if (!issueForm.studentId || !issueForm.bookId) {
      setFormError('Choose both a student and an available book.')
      return
    }
    writing.current = true
    setFormError('')
    setIssuing(true)
    try {
      const borrow = await issueDeskBorrow(issueForm.studentId, issueForm.bookId)
      notify(`Loan recorded. Due ${formatManilaDate(borrow.due_date)}.`, 'success')
      setIssueOpen(false)
      setTab('active')
      setWriteNotice('Loan recorded. Retry the directory read if refreshing fails; do not issue it again.')
      refresh()
    } catch (error) {
      setFormError(error.message)
      if (error.status === 0) {
        setIssueOpen(false)
        setWriteNotice('Issue outcome is uncertain. Refresh loans before issuing this copy again.')
        refresh()
      }
    } finally {
      writing.current = false
      setIssuing(false)
    }
  }

  // Update Return loan operation
  const handleReturnLoan = async () => {
    if (!returnTarget || writing.current) return
    writing.current = true
    setReturning(true)
    try {
      await returnBorrow(returnTarget.borrow_id)
      notify('Return recorded. The server assesses any overdue fine; refresh availability before lending again.', 'success')
      setReturnTarget(null)
      setWriteNotice('Return recorded. Retry the directory read if refreshing fails; do not return it again.')
      refresh()
    } catch (error) {
      notify(error.message, 'error')
      if (error.status === 0) {
        setReturnTarget(null)
        setWriteNotice('Return outcome is uncertain. Refresh loans before another action.')
        refresh()
      }
    } finally {
      writing.current = false
      setReturning(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Circulation"
        title="Borrow and Return"
        description="Approve student requests, issue a loan at the desk, or close one when the copy comes back. Overdue fines are created automatically on return."
        actions={
          <>
            <Button as={Link} to="/requests" variant="secondary">
              <Inbox size={16} />
              Requests{pendingCount ? ` (${pendingCount})` : ''}
            </Button>
             <Button onClick={openIssue} disabled={availableCount === 0}>
              <CalendarPlus size={16} />
              Issue a loan
            </Button>
          </>
        }
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
           ['Active loans (search)', current ? counts.active : '—', BookOpen, 'text-forest-700'],
           ['Loaded overdue', current ? counts.overdue : '—', Clock, 'text-red-600'],
           ['Returned (search)', current ? counts.returned : '—', RotateCcw, 'text-brass-700'],
           ['Available copies', availableCount ?? '—', CheckCircle2, 'text-ink'],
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
               { key: 'active', label: 'On loan', count: current ? counts.active : undefined },
               { key: 'overdue', label: 'Loaded overdue', count: current ? counts.overdue : undefined },
               { key: 'returned', label: 'Returned', count: current ? counts.returned : undefined },
               { key: 'all', label: 'All', count: current ? counts.all : undefined },
            ]}
          />
          <div className="mt-3">
            <SearchInput
              value={query}
               onChange={changeSearch}
               maxLength={100}
              placeholder="Search by student or book…"
              aria-label="Search loans"
            />
          </div>
        </div>

         {loading ? <p role="status" className="p-4 text-sm text-ink-muted">Loading loans…</p> : null}
         {loadError ? <p role="alert" className="p-4 text-sm text-red-700">
           Could not load loans: {loadError}{' '}
           <Button size="sm" variant="secondary" onClick={refresh}>Retry loans load</Button>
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
                    <th scope="col">Borrowed</th>
                    <th scope="col">Due</th>
                    <th scope="col">Issued by</th>
                    <th scope="col">Status</th>
                    <th scope="col" className="text-right">
                      Action
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((row) => (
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
                        <p className="font-medium text-ink-soft">
                          {row.student
                            ? `${row.student.first_name} ${row.student.last_name}`
                            : 'Former student'}
                        </p>
                         <p className="text-xs text-ink-faint">{row.student?.email || '—'}</p>
                      </td>
                       <td className="whitespace-nowrap text-xs">{formatManilaDate(row.borrow_date)}</td>
                      <td className="whitespace-nowrap text-xs">
                         <span className={row.loanState.key === 'overdue' ? 'font-semibold text-red-600' : ''}>
                           {formatManilaDate(row.due_date)}
                        </span>
                        {row.return_date ? (
                          <span className="block text-[11px] text-ink-faint">
                             returned {formatManilaDate(row.return_date)}
                          </span>
                        ) : null}
                      </td>
                      <td className="text-xs text-ink-muted">{issuedBy(row)}</td>
                      <td>
                        <Badge tone={row.loanState.tone}>{row.loanState.label}</Badge>
                      </td>
                      <td className="text-right">
                         {row.status === BORROW_STATUS.ACTIVE ? (
                          <Button size="sm" variant="secondary" onClick={() => setReturnTarget(row)}>
                            Return
                          </Button>
                         ) : (
                           <Button size="sm" variant="secondary" onClick={() => inspectFine(row)}>View fines</Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <ul className="divide-y divide-cream-200 lg:hidden">
              {visible.map((row) => (
                <li key={row.borrow_id} className="flex gap-3 p-4">
                  <BookCover book={row.book} className="h-20 w-14" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate font-medium text-ink">
                          {row.book?.title || 'Removed title'}
                        </p>
                        <p className="truncate text-xs text-ink-faint">
                          {row.student
                            ? `${row.student.first_name} ${row.student.last_name}`
                            : 'Former student'}
                        </p>
                      </div>
                      <Badge tone={row.loanState.tone}>{row.loanState.label}</Badge>
                    </div>
                    <p className="mt-2 text-[11px] text-ink-muted">
                       Borrowed {formatManilaDate(row.borrow_date)} · due{' '}
                       {formatManilaDate(row.due_date)}
                    </p>
                     {row.status === BORROW_STATUS.ACTIVE ? (
                      <Button
                        size="sm"
                        variant="secondary"
                        className="mt-2"
                        onClick={() => setReturnTarget(row)}
                      >
                        <RotateCcw size={13} />
                        Process return
                      </Button>
                    ) : (
                      <div className="mt-2">
                        <p className="text-[11px] text-ink-faint">Returned {formatManilaDate(row.return_date)}</p>
                        <Button size="sm" variant="secondary" onClick={() => inspectFine(row)}>View fines</Button>
                      </div>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </>
         ) : !loading && !loadError ? (
          <EmptyState
            icon={BookOpen}
            title={
              query
                ? 'No loans match that search'
                : tab === 'overdue'
                  ? 'Nothing overdue'
                  : tab === 'returned'
                    ? 'No returns yet'
                    : 'No active loans'
            }
            description={
              query
                ? 'Try another student name or book title.'
                : 'Issue a loan from the button above to get started.'
            }
            action={
              !query && tab !== 'overdue' ? (
                 <Button onClick={openIssue} disabled={availableCount === 0}>
                  <CalendarPlus size={16} />
                  Issue a loan
                </Button>
              ) : null
            }
          />
         ) : null}
       </div>
       {current && (tab === 'active' || tab === 'overdue' ? ['active'] : tab === 'returned' ? ['returned'] : ['active', 'returned']).map((status) =>
         current[status].items.length < current[status].total ? (
           <div key={status} className="flex justify-center">
             <Button variant="secondary" onClick={() => loadMore(status)} loading={moreLoading === status}>Load more {status} loans</Button>
           </div>
         ) : null)}

      <div className="flex items-start gap-3 rounded-2xl border border-cream-300 bg-cream-50 p-4 text-sm text-ink-muted">
        <UserRound size={18} className="mt-0.5 shrink-0 text-forest-600" aria-hidden="true" />
        <p>
          Student requests are reviewed on the Borrow requests page before a copy changes status.
           Loans issued directly at the desk appear here after refresh. The server assesses overdue fines
            on return; use View fines on a returned loan to inspect its recorded charges.
        </p>
      </div>
      {fineTarget ? <section className="card p-4" aria-label={`Fine details for loan ${fineTarget.borrow_id}`}>
        <div className="flex items-center justify-between gap-3">
          <h2 className="section-title">Recorded fines · {fineTarget.book?.title || 'Removed title'}</h2>
          <Button size="sm" variant="secondary" onClick={closeFine}>Close</Button>
        </div>
        {fineLoading ? <p role="status">Loading all matching recorded fines…</p> : null}
        {fineError ? <p role="alert">Could not complete the loan fine lookup: {fineError}{' '}
          <Button size="sm" variant="secondary" onClick={() => inspectFine(fineTarget)}>Retry lookup</Button>
        </p> : null}
        {fineDetail ? fineDetail.length ? <ul className="divide-y divide-cream-200">
          {fineDetail.map((fine) => <li key={fine.fine_id} className="py-2 text-sm">
            {fine.reason} · {pesoFine(fine.amount)} · {fine.status} · issued {fineDate(fine.issued_date)}
          </li>)}
        </ul> : <p className="text-sm text-ink-muted">No recorded fine for this loan.</p> : null}
      </section> : null}

      <Modal
        open={issueOpen}
        onClose={() => !issuing && setIssueOpen(false)}
        title="Issue a loan"
         description="The server assigns the due date: 14 days from issuance in Manila. Staff cannot override it."
        footer={
          <>
            <Button variant="secondary" disabled={issuing} onClick={() => setIssueOpen(false)}>
              Cancel
            </Button>
             <Button onClick={handleIssueDeskLoan} loading={issuing} disabled={optionsLoading || !bookOptions?.items.length}>
              Record loan
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {formError ? (
            <div
              role="alert"
              className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
            >
              {formError}
            </div>
          ) : null}

           {optionError ? <p role="alert">Could not load desk options: {optionError}{' '}
             <Button size="sm" variant="secondary" onClick={() => setRetry((value) => value + 1)}>Retry options</Button>
           </p> : null}
           {optionsLoading ? <p role="status">Loading desk options…</p> : null}
           <Select
            label="Student"
            value={issueForm.studentId}
            onChange={(event) => {
              setIssueForm((current) => ({ ...current, studentId: event.target.value }))
              if (formError) setFormError('')
            }}
            required
          >
            <option value="">Choose a student…</option>
             {(studentOptions?.items || []).map((student) => (
               <option key={student.student_id} value={student.student_id}>
                 {student.first_name} {student.last_name} · {student.email}
              </option>
            ))}
           </Select>
           {studentOptions && studentOptions.items.length < studentOptions.total ? (
             <Button size="sm" variant="secondary" disabled={optionsLoading} onClick={async () => {
               if (optionsLoading) return
               setOptionsLoading(true)
               try {
                 const next = await listStudents({ offset: studentOptions.items.length })
                 setStudentOptions((previous) => ({ ...next, items: [...previous.items, ...next.items] }))
               } catch (failure) { setOptionError(failure.message) }
               finally { setOptionsLoading(false) }
             }}>Load more students</Button>
           ) : null}

          <Select
            label="Available copy"
            value={issueForm.bookId}
            onChange={(event) => {
              setIssueForm((current) => ({ ...current, bookId: event.target.value }))
              if (formError) setFormError('')
            }}
            hint={
               bookOptions?.total
                 ? `${bookOptions.total} copies are ready to lend.`
                : 'No copies are available right now.'
            }
            required
          >
            <option value="">Choose a book…</option>
             {(bookOptions?.items || []).map((book) => (
              <option key={book.book_id} value={book.book_id}>
                {book.title} — {book.author}
              </option>
            ))}
           </Select>
           {bookOptions && bookOptions.items.length < bookOptions.total ? (
             <Button size="sm" variant="secondary" disabled={optionsLoading} onClick={async () => {
               if (optionsLoading) return
               setOptionsLoading(true)
               try {
                 const next = await listBooks({ status: BOOK_STATUS.AVAILABLE, offset: bookOptions.items.length })
                 setBookOptions((previous) => ({ ...next, items: [...previous.items, ...next.items] }))
               } catch (failure) { setOptionError(failure.message) }
               finally { setOptionsLoading(false) }
             }}>Load more available copies</Button>
           ) : null}

          <div className="rounded-xl border border-cream-200 bg-cream-50 p-3 text-xs leading-relaxed text-ink-muted">
            Limits are enforced automatically: five active loans per student, no duplicate copies,
            and no borrowing while fines are unpaid.
          </div>
        </div>
      </Modal>

      <ConfirmDialog
        open={Boolean(returnTarget)}
        onClose={() => !returning && setReturnTarget(null)}
        onConfirm={handleReturnLoan}
        loading={returning}
         tone={returnTarget && manilaDaysUntil(returnTarget.due_date) < 0 ? 'danger' : 'primary'}
        title="Process this return?"
        description={
          returnTarget
             ? manilaDaysUntil(returnTarget.due_date) < 0
               ? `${returnTarget.book?.title || 'This copy'} is overdue. The server will assess any overdue fine on return; amounts are shown in Phase 7.`
              : `${returnTarget.book?.title || 'This copy'} will be marked available and the loan closed for ${
                  returnTarget.student?.first_name || 'the student'
                }.`
            : ''
        }
         confirmLabel={returnTarget && manilaDaysUntil(returnTarget.due_date) < 0 ? 'Process overdue return' : 'Confirm return'}
      />
    </div>
  )
}
