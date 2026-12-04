import { useEffect, useRef, useState } from 'react'
import {
  CircleDollarSign,
  HandCoins,
  ReceiptText,
  SearchX,
  ShieldCheck,
  Wallet,
} from 'lucide-react'
import { useToast } from '../../context/ToastContext'
import { issueFine, listStaffEstimates, listStaffFines, payFine, waiveFine } from '../../lib/fineRequests'
import { fineDate, pesoFine } from '../../lib/fineMoney'
import { listStaffBorrows } from '../../lib/borrowRequests'
import { listStudents } from '../../lib/studentRequests'
import { FINE_REASONS, FINE_STATUS } from '../../lib/constants'
import { formatManilaDate } from '../../lib/borrowDates'
import PageHeader from '../../components/ui/PageHeader'
import Button from '../../components/ui/Button'
import Badge from '../../components/ui/Badge'
import Modal from '../../components/ui/Modal'
import ConfirmDialog from '../../components/ui/ConfirmDialog'
import Input from '../../components/ui/Input'
import Select from '../../components/ui/Select'
import SearchInput from '../../components/ui/SearchInput'
import Tabs from '../../components/ui/Tabs'
import EmptyState from '../../components/ui/EmptyState'

export default function ManageFines() {
  const { notify } = useToast()
  const [fineView, setFineView] = useState(null)
  const [estimates, setEstimates] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [loading, setLoading] = useState(true)
  const [more, setMore] = useState(false)
  const [estimateMore, setEstimateMore] = useState(false)
  const [retry, setRetry] = useState(0)
  const [writeNotice, setWriteNotice] = useState('')
  const generation = useRef(0)
  const writing = useRef(false)
  const pageBusy = useRef(false)
  const estimateBusy = useRef(false)
  const [tab, setTab] = useState('all')
  const [query, setQuery] = useState('')
  const [reason, setReason] = useState('all')
  const [issueOpen, setIssueOpen] = useState(false)
  const [issueForm, setIssueForm] = useState({
    studentId: '',
    reason: 'Damaged',
    amount: '',
    borrowId: '',
  })
  const [formError, setFormError] = useState('')
  const [issuing, setIssuing] = useState(false)
  const [action, setAction] = useState(null)
  const [working, setWorking] = useState(false)
  const [studentOptions, setStudentOptions] = useState(null)
  const [inactiveStudents, setInactiveStudents] = useState(false)
  const [loanOptions, setLoanOptions] = useState(null)
  const [optionError, setOptionError] = useState('')
  const [optionsLoading, setOptionsLoading] = useState(false)
  const optionGeneration = useRef(0)
  const loanGeneration = useRef(0)
  const search = query.trim().slice(0, 100)
  useEffect(() => {
    const request = ++generation.current
    const controller = new AbortController()
    setFineView(null)
    setEstimates(null)
    setLoading(true)
    setLoadError('')
    Promise.all([
      listStaffFines({ q: search, status: tab === 'all' ? undefined : tab,
        reason: reason === 'all' ? undefined : reason, signal: controller.signal }),
      listStaffEstimates({ signal: controller.signal }),
    ]).then(([fines, accruals]) => {
      if (request === generation.current) {
        setFineView(fines)
        setEstimates(accruals)
        setWriteNotice('')
      }
    }).catch((failure) => {
      if (request === generation.current && failure.name !== 'AbortError') setLoadError(failure.message)
    }).finally(() => { if (request === generation.current) setLoading(false) })
    return () => { generation.current++; controller.abort() }
  }, [search, tab, reason, retry])
  useEffect(() => {
    if (!issueOpen) return undefined
    const request = ++optionGeneration.current
    const controller = new AbortController()
    setOptionsLoading(true)
    setOptionError('')
    setStudentOptions(null)
    listStudents({ isActive: !inactiveStudents, signal: controller.signal }).then((students) => {
      if (optionGeneration.current === request) setStudentOptions(students)
    }).catch((failure) => {
      if (optionGeneration.current === request && failure.name !== 'AbortError') setOptionError(failure.message)
    }).finally(() => { if (optionGeneration.current === request) setOptionsLoading(false) })
    return () => { optionGeneration.current++; controller.abort() }
  }, [issueOpen, inactiveStudents])
  useEffect(() => {
    if (!issueOpen || !issueForm.studentId) { setLoanOptions(null); return undefined }
    const request = ++loanGeneration.current
    const controller = new AbortController()
    setLoanOptions(null)
    setOptionsLoading(true)
    setOptionError('')
    Promise.all(['active', 'returned'].map((status) =>
      listStaffBorrows({ studentId: Number(issueForm.studentId), status, signal: controller.signal }),
    )).then(([active, returned]) => {
      if (request === loanGeneration.current) setLoanOptions({ active, returned })
    }).catch((failure) => {
      if (request === loanGeneration.current && failure.name !== 'AbortError') setOptionError(failure.message)
    }).finally(() => { if (request === loanGeneration.current) setOptionsLoading(false) })
    return () => { loanGeneration.current++; controller.abort() }
  }, [issueOpen, issueForm.studentId])
  const visible = fineView?.items || []
  const totals = fineView?.recorded_totals || {}
  const counts = { all: (totals.unpaid_count || 0) + (totals.paid_count || 0) + (totals.waived_count || 0),
    unpaid: totals.unpaid_count, paid: totals.paid_count, waived: totals.waived_count }
  const studentBorrows = [...(loanOptions?.active.items || []), ...(loanOptions?.returned.items || [])]
  const eligibleToSettle = (fine) => fine.status === FINE_STATUS.UNPAID
    && !(fine.reason === 'Overdue' && fine.borrow?.status === 'active')
  function refresh() { generation.current++; setFineView(null); setEstimates(null); setRetry((n) => n + 1) }
  async function loadMore(estimate = false) {
    const current = estimate ? estimates : fineView
    const lock = estimate ? estimateBusy : pageBusy
    if (!current || lock.current || current.items.length >= current.total) return
    lock.current = true
    const request = generation.current
    if (estimate) setEstimateMore(true)
    else setMore(true)
    try {
      const next = estimate
        ? await listStaffEstimates({ offset: current.items.length })
        : await listStaffFines({ q: search, status: tab === 'all' ? undefined : tab,
          reason: reason === 'all' ? undefined : reason, offset: current.items.length })
      if (request === generation.current) {
        const update = (old) => old ? { ...next, items: [...old.items, ...next.items] } : null
        if (estimate) setEstimates(update)
        else setFineView(update)
        setLoadError('')
      }
    } catch (failure) {
      if (request === generation.current) setLoadError(failure.message)
    } finally {
      lock.current = false
      if (request === generation.current) {
        if (estimate) setEstimateMore(false)
        else setMore(false)
      }
    }
  }

  const openIssue = () => {
    setIssueForm({ studentId: '', reason: 'Damaged', amount: '', borrowId: '' })
    setFormError('')
    setIssueOpen(true)
  }
  // Issue operation
  const handleIssueFine = async () => {
    if (writing.current) return
    writing.current = true
    setFormError('')
    setIssuing(true)
    try {
      const issued = await issueFine(issueForm)
      notify(`${pesoFine(issued.amount)} fine issued.`, 'success')
      setIssueOpen(false)
      setWriteNotice('Fine issued. Retry the read if refresh fails; do not issue it again.')
      refresh()
    } catch (error) {
      setFormError(error.message)
      if (error.status === 0) {
        setIssueOpen(false)
        setWriteNotice('Issue outcome uncertain. Check recorded fines before another write.')
        refresh()
      }
    } finally {
      writing.current = false
      setIssuing(false)
    }
  }

  const settleFine = async (operation, message, tone) => {
    if (!action || writing.current || !eligibleToSettle(action.fine)) return
    writing.current = true
    setWorking(true)
    try {
      await operation(action.fine.fine_id)
      notify(message, tone)
      setAction(null)
      setWriteNotice('Settlement saved. Retry the read if refresh fails; do not repeat the payment or waiver.')
      refresh()
    } catch (error) {
      notify(error.message, 'error')
      if (error.status === 0) {
        setAction(null)
        setWriteNotice('Settlement outcome uncertain. Check recorded fines before another write.')
        refresh()
      }
    } finally {
      writing.current = false
      setWorking(false)
    }
  }

  // Pay operation
  const handlePayFine = () => {
    if (!action) return
    settleFine(payFine, `${pesoFine(action.fine.amount)} marked as paid.`, 'success')
  }

  // Waive operation
  const handleWaiveFine = () => {
    if (!action) return
    settleFine(waiveFine, `${pesoFine(action.fine.amount)} fine waived.`, 'info')
  }

  const handleAction = () => {
    if (action?.type === 'pay') handlePayFine()
    else if (action?.type === 'waive') handleWaiveFine()
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Fines"
        title="Fines and Payments"
        description="Collect or waive charges, or record a manual fine for a damaged or lost copy. Overdue fines are created automatically when a late loan is returned."
        actions={
          <Button onClick={openIssue}>
            <ReceiptText size={16} />
            Issue a fine
          </Button>
        }
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ['Outstanding', fineView ? pesoFine(totals.unpaid) : '—', Wallet, 'text-red-600'],
          ['Collected', fineView ? pesoFine(totals.paid) : '—', CircleDollarSign, 'text-forest-700'],
          ['Waived', fineView ? pesoFine(totals.waived) : '—', HandCoins, 'text-ink'],
          ['Open charges', fineView ? totals.unpaid_count : '—', ShieldCheck, 'text-brass-700'],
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
      {loading ? <p role="status">Loading fine records and estimates…</p> : null}
      {loadError ? <p role="alert">Could not load fine information: {loadError}{' '}
        <Button size="sm" variant="secondary" onClick={refresh}>Retry reads</Button>
      </p> : null}
      {writeNotice && loadError ? <p role="status">{writeNotice}</p> : null}
      {estimates ? <section className="card p-4">
        <h2 className="section-title">Accruing estimates (not recorded fines)</h2>
        <p className="mt-1 text-sm text-ink-muted">
          {pesoFine(estimates.estimated_total)} estimated as of {fineDate(estimates.as_of_date)} across {estimates.total} loans.
          An existing Overdue fine, even paid or waived, can exclude an active loan from these estimates.
        </p>
        <ul className="mt-3 divide-y divide-cream-200">
          {estimates.items.map((item) => <li key={item.borrow.borrow_id} className="py-2 text-sm text-ink">
            {item.student.first_name} {item.student.last_name} · {item.book.title} · {item.days_late} days late · est. {pesoFine(item.estimated_amount)}
          </li>)}
        </ul>
        {estimates.items.length < estimates.total ? <Button variant="secondary" loading={estimateMore}
          onClick={() => loadMore(true)}>Load more estimates</Button> : null}
      </section> : null}

      <div className="card overflow-hidden">
        <div className="space-y-3 border-b border-cream-200 p-4 sm:p-5">
          <Tabs
            value={tab}
            onChange={setTab}
            items={[
              { key: 'all', label: 'All', count: fineView ? counts.all : undefined },
              { key: 'unpaid', label: 'Unpaid', count: counts.unpaid },
              { key: 'paid', label: 'Paid', count: counts.paid },
              { key: 'waived', label: 'Waived', count: counts.waived },
            ]}
          />
          <div className="grid gap-3 sm:grid-cols-[1.6fr_1fr]">
            <SearchInput
              value={query}
              onChange={setQuery}
              maxLength={100}
              placeholder="Search by student or book…"
              aria-label="Search fines"
            />
            <Select
              aria-label="Filter by reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              className="h-[42px]"
            >
              <option value="all">All reasons</option>
              {FINE_REASONS.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </Select>
          </div>
        </div>

        {fineView ? <p className="px-4 py-2 text-xs text-ink-faint">{visible.length} of {fineView.total} matching recorded fines loaded.</p> : null}
        {visible.length ? (
          <>
            <div className="hidden lg:block">
              <table className="table-base">
                <thead>
                  <tr>
                    <th scope="col">Student</th>
                    <th scope="col">Reason</th>
                    <th scope="col">Related book</th>
                    <th scope="col">Amount</th>
                    <th scope="col">Issued</th>
                    <th scope="col">Status</th>
                    <th scope="col" className="text-right">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((fine) => (
                    <tr key={fine.fine_id}>
                      <td>
                        <p className="font-medium text-ink-soft">
                          {fine.student
                            ? `${fine.student.first_name} ${fine.student.last_name}`
                            : 'Former student'}
                        </p>
                        <p className="text-xs text-ink-faint">{fine.student?.email || '—'}</p>
                      </td>
                      <td>
                        <Badge
                          tone={
                            fine.reason === 'Overdue'
                              ? 'warning'
                              : fine.reason === 'Lost'
                                ? 'danger'
                                : 'neutral'
                          }
                        >
                          {fine.reason}
                        </Badge>
                      </td>
                      <td className="max-w-[14rem] truncate text-xs">
                        {fine.book?.title || <span className="text-ink-faint">Manual charge</span>}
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
                        {fine.paid_date ? (
                          <span className="mt-0.5 block text-[10px] text-ink-faint">
                            {fineDate(fine.paid_date)}
                          </span>
                        ) : null}
                      </td>
                      <td>
                         {eligibleToSettle(fine) ? (
                          <div className="flex items-center justify-end gap-1.5">
                            <Button
                              size="sm"
                              onClick={() => setAction({ fine, type: 'pay' })}
                            >
                              Mark paid
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setAction({ fine, type: 'waive' })}
                            >
                              Waive
                            </Button>
                          </div>
                        ) : (
                           <p className="text-right text-xs text-ink-faint">
                             {fine.status === FINE_STATUS.UNPAID ? 'Return loan first' : 'Settled'}
                           </p>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <ul className="divide-y divide-cream-200 lg:hidden">
              {visible.map((fine) => (
                <li key={fine.fine_id} className="p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-ink">
                        {fine.student
                          ? `${fine.student.first_name} ${fine.student.last_name}`
                          : 'Former student'}
                      </p>
                      <p className="truncate text-xs text-ink-faint">
                        {fine.book?.title || 'Manual charge'} · {fine.reason}
                      </p>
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

                  <div className="mt-2 flex items-end justify-between gap-3">
                    <p className="text-[11px] text-ink-faint">
                      Issued {fineDate(fine.issued_date)}
                    </p>
                    <p className="font-display text-xl font-semibold text-ink">{pesoFine(fine.amount)}</p>
                  </div>

                   {eligibleToSettle(fine) ? (
                    <div className="mt-2 flex gap-2">
                      <Button size="sm" onClick={() => setAction({ fine, type: 'pay' })}>
                        Mark paid
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => setAction({ fine, type: 'waive' })}
                      >
                        Waive
                      </Button>
                    </div>
                   ) : fine.status === FINE_STATUS.UNPAID ? (
                     <p className="mt-2 text-xs text-ink-muted">Return loan first to settle this Overdue fine.</p>
                   ) : null}
                </li>
              ))}
            </ul>
          </>
        ) : !loading && !loadError && fineView ? (
          <EmptyState
            icon={SearchX}
            title={query || reason !== 'all' ? 'No fines match' : 'No fines on record'}
            description={
              query || reason !== 'all'
                ? 'Try another student, book or reason.'
                : 'Late returns and manual charges will appear here.'
            }
            action={
              query || reason !== 'all' ? (
                <Button
                  variant="secondary"
                  onClick={() => {
                    setQuery('')
                    setReason('all')
                  }}
                >
                  Clear filters
                </Button>
              ) : null
            }
          />
        ) : null}
      </div>
      {fineView && visible.length < fineView.total ? <Button variant="secondary" loading={more} onClick={() => loadMore()}>Load more recorded fines</Button> : null}

      <Modal
        open={issueOpen}
        onClose={() => !issuing && setIssueOpen(false)}
        title="Issue a fine"
        description="Issue a Damaged or Lost charge; overdue fines are assessed automatically on return. Enter an exact amount (up to two decimals)."
        footer={
          <>
            <Button variant="secondary" disabled={issuing} onClick={() => setIssueOpen(false)}>
              Cancel
            </Button>
            <Button onClick={handleIssueFine} loading={issuing} disabled={optionsLoading || !studentOptions}>
              Issue fine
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
          {optionError ? <p role="alert">Could not load Student or loan options: {optionError}</p> : null}
          {optionsLoading ? <p role="status">Loading options…</p> : null}
          <label className="flex items-center gap-2 text-sm text-ink-muted">
            <input type="checkbox" checked={inactiveStudents} onChange={(event) => {
              setInactiveStudents(event.target.checked)
              setIssueForm((current) => ({ ...current, studentId: '', borrowId: '' }))
              setLoanOptions(null)
            }} />
            Select inactive Student (historical charge)
          </label>

          <Select
            label="Student"
            value={issueForm.studentId}
            onChange={(event) =>
              setIssueForm((current) => ({
                ...current,
                studentId: event.target.value,
                borrowId: '',
              }))
            }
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
            <Button variant="secondary" size="sm" disabled={optionsLoading} onClick={async () => {
              if (optionsLoading) return
              const request = optionGeneration.current
              const active = !inactiveStudents
              setOptionsLoading(true)
              try {
                const next = await listStudents({ isActive: active, offset: studentOptions.items.length })
                if (request === optionGeneration.current) {
                  setStudentOptions((previous) => previous ? { ...next, items: [...previous.items, ...next.items] } : null)
                }
              } catch (failure) {
                if (request === optionGeneration.current) setOptionError(failure.message)
              } finally {
                if (request === optionGeneration.current) setOptionsLoading(false)
              }
            }}>Load more students</Button>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2">
            <Select
              label="Reason"
              value={issueForm.reason}
              onChange={(event) =>
                setIssueForm((current) => ({ ...current, reason: event.target.value }))
              }
              required
            >
              {['Damaged', 'Lost'].map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </Select>
            <Input
              label="Amount (₱)"
              type="text"
              inputMode="decimal"
              placeholder="0.00"
              value={issueForm.amount}
              onChange={(event) =>
                setIssueForm((current) => ({ ...current, amount: event.target.value }))
              }
              required
            />
          </div>

          <Select
            label="Related loan (optional)"
            value={issueForm.borrowId}
            onChange={(event) =>
              setIssueForm((current) => ({ ...current, borrowId: event.target.value }))
            }
            hint="Link the charge to a specific checkout, or leave blank for a manual charge."
            disabled={!issueForm.studentId}
          >
            <option value="">No linked loan</option>
            {studentBorrows.map((borrow) => (
                <option key={borrow.borrow_id} value={borrow.borrow_id}>
                  {borrow.book?.title || 'Removed title'} · {formatManilaDate(borrow.borrow_date)} ·{' '}
                  {borrow.return_date ? 'returned' : 'active'}
                </option>
            ))}
          </Select>
          {loanOptions && ['active', 'returned'].map((status) =>
            loanOptions[status].items.length < loanOptions[status].total ? (
              <Button key={status} size="sm" variant="secondary" disabled={optionsLoading} onClick={async () => {
                if (optionsLoading) return
                const request = loanGeneration.current
                const studentId = Number(issueForm.studentId)
                setOptionsLoading(true)
                try {
                  const next = await listStaffBorrows({ studentId,
                    status, offset: loanOptions[status].items.length })
                  if (request === loanGeneration.current) {
                    setLoanOptions((previous) => previous ? { ...previous,
                      [status]: { ...next, items: [...previous[status].items, ...next.items] } } : null)
                  }
                } catch (failure) {
                  if (request === loanGeneration.current) setOptionError(failure.message)
                } finally {
                  if (request === loanGeneration.current) setOptionsLoading(false)
                }
              }}>Load more {status} loans</Button>
            ) : null)}

          <div className="rounded-xl border border-cream-200 bg-cream-50 p-3 text-xs leading-relaxed text-ink-muted">
            Issuing a fine blocks the student from new loans until it is paid or waived.
          </div>
        </div>
      </Modal>

      <ConfirmDialog
        open={Boolean(action)}
        onClose={() => !working && setAction(null)}
        onConfirm={handleAction}
        loading={working}
        tone={action?.type === 'waive' ? 'brass' : 'primary'}
        title={
          action?.type === 'pay'
            ? 'Mark this fine as paid?'
            : action?.type === 'waive'
              ? 'Waive this fine?'
              : ''
        }
        description={
          action
            ? action.type === 'pay'
              ? `${pesoFine(action.fine.amount)} will be recorded as collected today for ${
                  action.fine.student?.first_name || 'the student'
                }.`
              : `${pesoFine(action.fine.amount)} will be forgiven. The charge stays visible as waived but no longer blocks borrowing.`
            : ''
        }
        confirmLabel={action?.type === 'pay' ? 'Mark paid' : 'Waive fine'}
      />
    </div>
  )
}
