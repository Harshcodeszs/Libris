import { useEffect, useRef, useState } from 'react'
import {
  BookMarked,
  BookOpen,
  ReceiptText,
  SearchX,
  UserRound,
  Users,
  Wallet,
} from 'lucide-react'
import { getStaffStudent, listStudents } from '../../lib/studentRequests'
import { listStaffBorrows } from '../../lib/borrowRequests'
import { listStaffFines } from '../../lib/fineRequests'
import { fineDate, pesoFine } from '../../lib/fineMoney'
import { formatManilaDate } from '../../lib/borrowDates'
import { fullName, peso } from '../../lib/format'
import PageHeader from '../../components/ui/PageHeader'
import SearchInput from '../../components/ui/SearchInput'
import Badge from '../../components/ui/Badge'
import Button from '../../components/ui/Button'
import Avatar from '../../components/ui/Avatar'
import Modal from '../../components/ui/Modal'
import EmptyState from '../../components/ui/EmptyState'

export function summarizeLoadedStudents(students) {
  return {
    withFines: students.filter((student) => Number(student.unpaid_total) > 0).length,
    withLoans: students.filter((student) => student.active_count > 0).length,
    totalUnpaidCents: students.reduce((sum, student) => {
      const [whole, fraction = ''] = String(student.unpaid_total).split('.')
      return sum + Number(whole) * 100 + Number(fraction.padEnd(2, '0').slice(0, 2))
    }, 0),
  }
}

export default function ManageStudents() {
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState(null)
  const [page, setPage] = useState(null)
  const [loading, setLoading] = useState(true)
  const [moreLoading, setMoreLoading] = useState(false)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const [detailState, setDetailState] = useState(null)
  const [borrowPage, setBorrowPage] = useState(null)
  const [finePage, setFinePage] = useState(null)
  const [fineError, setFineError] = useState('')
  const [fineLoading, setFineLoading] = useState(false)
  const [fineMore, setFineMore] = useState(false)
  const fineGeneration = useRef(0)
  const fineController = useRef(null)
  const [borrowError, setBorrowError] = useState('')
  const [borrowLoading, setBorrowLoading] = useState(false)
  const [borrowMore, setBorrowMore] = useState(false)
  const borrowGeneration = useRef(0)
  const borrowController = useRef(null)
  const generation = useRef(0)
  const moreController = useRef(null)
  const detailGeneration = useRef(0)
  const search = query.trim()
  const currentPage = page?.search === search ? page : null
  const students = currentPage?.items || []
  const total = currentPage?.total ?? 0
  const { withFines, withLoans, totalUnpaidCents } = summarizeLoadedStudents(students)

  useEffect(() => {
    const request = ++generation.current
    const controller = new AbortController()
    setLoading(true)
    setError('')
    listStudents({ q: search, signal: controller.signal }).then((result) => {
      if (generation.current === request) setPage({ ...result, search })
    }).catch((failure) => {
      if (generation.current === request && failure.name !== 'AbortError') setError(failure.message)
    }).finally(() => {
      if (generation.current === request) setLoading(false)
    })
    return () => { generation.current++; controller.abort(); moreController.current?.abort() }
  }, [search, retry])

  useEffect(() => {
    if (!selected) return undefined
    const request = ++detailGeneration.current
    const controller = new AbortController()
    setDetailState(null)
    getStaffStudent(selected.student_id, { signal: controller.signal }).then((student) => {
      if (detailGeneration.current === request) setDetailState({ request, student })
    }).catch((failure) => {
      if (detailGeneration.current === request && failure.name !== 'AbortError') {
        setDetailState({ request, error: failure.message })
      }
    })
    return () => { detailGeneration.current++; controller.abort() }
  }, [selected])

  useEffect(() => {
    if (!selected) return undefined
    const request = ++fineGeneration.current
    const controller = new AbortController()
    setFinePage(null)
    setFineError('')
    setFineLoading(true)
    listStaffFines({ studentId: selected.student_id, signal: controller.signal }).then((result) => {
      if (fineGeneration.current === request) setFinePage({ ...result, studentId: selected.student_id })
    }).catch((failure) => {
      if (fineGeneration.current === request && failure.name !== 'AbortError') setFineError(failure.message)
    }).finally(() => { if (fineGeneration.current === request) setFineLoading(false) })
    return () => { fineGeneration.current++; controller.abort(); fineController.current?.abort() }
  }, [selected])

  async function loadStudentFines() {
    if (!selected || !finePage || fineController.current || finePage.items.length >= finePage.total) return
    const request = fineGeneration.current
    const controller = new AbortController()
    fineController.current = controller
    setFineMore(true)
    setFineError('')
    try {
      const next = await listStaffFines({ studentId: selected.student_id,
        offset: finePage.items.length, signal: controller.signal })
      if (fineGeneration.current === request && !controller.signal.aborted) {
        setFinePage((previous) => previous?.studentId === selected.student_id
          ? { ...next, studentId: selected.student_id, items: [...previous.items, ...next.items] } : previous)
      }
    } catch (failure) {
      if (fineGeneration.current === request && failure.name !== 'AbortError') setFineError(failure.message)
    } finally {
      if (fineController.current === controller) fineController.current = null
      if (fineGeneration.current === request) setFineMore(false)
    }
  }

  useEffect(() => {
    if (!selected) return undefined
    const request = ++borrowGeneration.current
    const controller = new AbortController()
    setBorrowPage(null)
    setBorrowError('')
    setBorrowLoading(true)
    listStaffBorrows({ studentId: selected.student_id, signal: controller.signal }).then((result) => {
      if (borrowGeneration.current === request) setBorrowPage({ ...result, studentId: selected.student_id })
    }).catch((failure) => {
      if (borrowGeneration.current === request && failure.name !== 'AbortError') setBorrowError(failure.message)
    }).finally(() => { if (borrowGeneration.current === request) setBorrowLoading(false) })
    return () => { borrowGeneration.current++; controller.abort(); borrowController.current?.abort() }
  }, [selected])

  async function loadStudentBorrows() {
    if (!selected || borrowController.current || !borrowPage || borrowPage.items.length >= borrowPage.total) return
    const request = borrowGeneration.current
    const controller = new AbortController()
    borrowController.current = controller
    setBorrowMore(true)
    setBorrowError('')
    try {
      const next = await listStaffBorrows({ studentId: selected.student_id,
        offset: borrowPage.items.length, signal: controller.signal })
      if (borrowGeneration.current === request && !controller.signal.aborted) {
        setBorrowPage((previous) => previous?.studentId === selected.student_id
          ? { ...next, studentId: selected.student_id, items: [...previous.items, ...next.items] } : previous)
      }
    } catch (failure) {
      if (borrowGeneration.current === request && failure.name !== 'AbortError') setBorrowError(failure.message)
    } finally {
      if (borrowController.current === controller) borrowController.current = null
      if (borrowGeneration.current === request) setBorrowMore(false)
    }
  }

  function changeSearch(value) {
    if (value.trim() === search) { setQuery(value); return }
    generation.current++
    moreController.current?.abort()
    moreController.current = null
    setMoreLoading(false)
    setQuery(value)
    setPage(null)
    setLoading(true)
    setError('')
    setSelected(null)
  }

  async function loadMore() {
    if (!currentPage || moreController.current || students.length >= total) return
    const request = generation.current
    const controller = new AbortController()
    moreController.current = controller
    setMoreLoading(true)
    setError('')
    try {
      const next = await listStudents({ q: search, offset: students.length, signal: controller.signal })
      if (generation.current === request && !controller.signal.aborted) {
        setPage((previous) => previous?.search === search
          ? { ...previous, items: [...previous.items, ...next.items], total: next.total } : previous)
      }
    } catch (failure) {
      if (generation.current === request && failure.name !== 'AbortError') setError(failure.message)
    } finally {
      if (moreController.current === controller) moreController.current = null
      if (generation.current === request) setMoreLoading(false)
    }
  }

  function closeDetail() {
    detailGeneration.current++
    setSelected(null)
    setDetailState(null)
    borrowGeneration.current++
    borrowController.current?.abort()
    setBorrowPage(null)
    fineGeneration.current++
    fineController.current?.abort()
    setFinePage(null)
  }

  const detail = detailState?.request === detailGeneration.current
    && detailState.student?.student_id === selected?.student_id ? detailState.student : null
  const detailError = detailState?.request === detailGeneration.current ? detailState.error : null

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Students"
        title="Student Directory"
        description="Look up a borrower, check their current loans and see any outstanding fines. Records are read-only here."
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ['Active students (search)', currentPage ? total : '—', Users, 'text-ink'],
          ['Loaded with active loans', currentPage ? withLoans : '—', BookMarked, 'text-forest-700'],
          ['Loaded with unpaid fines', currentPage ? withFines : '—', ReceiptText, 'text-brass-700'],
          ['Loaded outstanding', currentPage ? peso(totalUnpaidCents / 100) : '—', Wallet, 'text-red-600'],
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

      <div className="card p-4 sm:p-5">
        <SearchInput
          value={query}
          onChange={changeSearch}
          maxLength={100}
          placeholder="Search by name, email or student ID…"
          aria-label="Search students"
          className="max-w-xl"
        />
        <p className="mt-3 text-xs text-ink-faint" aria-live="polite">
          {loading && !currentPage ? 'Loading students…' : `${students.length} of ${total} matching active students loaded.`}
        </p>
      </div>

      {error ? (
        <div role="alert" className="card p-4 text-sm text-red-700">
          Could not load students: {error}{' '}
          {!currentPage ? <Button variant="secondary" size="sm" onClick={() => setRetry((n) => n + 1)}>Retry</Button> : null}
        </div>
      ) : null}
      {students.length ? (
        <>
          <div className="table-wrap hidden md:block">
            <table className="table-base">
              <thead>
                <tr>
                  <th scope="col">Student</th>
                  <th scope="col">Contact</th>
                  <th scope="col">Active loans</th>
                  <th scope="col">Unpaid fines</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="text-right">
                    Record
                  </th>
                </tr>
              </thead>
              <tbody>
                {students.map((student) => (
                  <tr key={student.student_id}>
                    <td>
                      <div className="flex items-center gap-3">
                        <Avatar
                          firstName={student.first_name}
                          lastName={student.last_name}
                          role="student"
                          size="sm"
                        />
                        <div className="min-w-0">
                          <p className="font-medium text-ink">{fullName(student)}</p>
                          <p className="truncate text-xs text-ink-faint">{student.email}</p>
                        </div>
                      </div>
                    </td>
                    <td className="whitespace-nowrap text-xs">{student.contact_number}</td>
                    <td className="text-xs">
                      <span className="font-medium text-ink">
                        {student.active_count} / {student.max_loan}
                      </span>
                    </td>
                    <td className="text-xs">
                      <span
                        className={
                          Number(student.unpaid_total) > 0 ? 'font-semibold text-red-600' : 'text-ink-faint'
                        }
                      >
                        {peso(student.unpaid_total)}
                      </span>
                    </td>
                    <td>
                      {Number(student.unpaid_total) > 0 ? (
                        <Badge tone="warning">Fines due</Badge>
                      ) : student.active_count >= student.max_loan ? (
                        <Badge tone="neutral">At limit</Badge>
                      ) : (
                        <Badge tone="neutral">Below limit</Badge>
                      )}
                    </td>
                    <td className="text-right">
                      <Button size="sm" variant="secondary" onClick={() => setSelected(student)}>
                        View
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <ul className="space-y-3 md:hidden">
            {students.map((student) => (
              <li key={student.student_id} className="card flex items-center gap-3 p-4">
                <Avatar
                  firstName={student.first_name}
                  lastName={student.last_name}
                  role="student"
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium text-ink">{fullName(student)}</p>
                  <p className="truncate text-xs text-ink-faint">{student.email}</p>
                  <p className="mt-1 text-[11px] text-ink-muted">
                    {student.active_count} active ·{' '}
                    <span className={Number(student.unpaid_total) > 0 ? 'text-red-600' : ''}>
                      {peso(student.unpaid_total)} unpaid
                    </span>
                  </p>
                </div>
                <Button size="sm" variant="secondary" onClick={() => setSelected(student)}>
                  View
                </Button>
              </li>
            ))}
          </ul>
        </>
      ) : !loading && !error ? (
        <div className="card">
          <EmptyState
            icon={SearchX}
            title="No students match"
            description="Try a different name, email or student ID."
            action={
              <Button variant="secondary" onClick={() => changeSearch('')}>
                Clear search
              </Button>
            }
          />
        </div>
      ) : null}
      {students.length < total && currentPage ? (
        <div className="flex justify-center">
          <Button variant="secondary" loading={moreLoading} onClick={loadMore}>Load more students</Button>
        </div>
      ) : null}

      <Modal
        open={Boolean(selected)}
        onClose={closeDetail}
        title={selected ? fullName(selected) : 'Student record'}
        description={selected ? selected.email : ''}
        size="lg"
        footer={
          <Button variant="secondary" onClick={closeDetail}>
            Close
          </Button>
        }
      >
        {selected && detailError ? <p role="alert">Could not load student record: {detailError}</p> : null}
        {selected && !detail && !detailError ? <p role="status">Loading student record…</p> : null}
        {selected && detail ? (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-3 rounded-xl border border-cream-200 bg-cream-50 p-4">
              <Avatar
                firstName={detail.first_name}
                lastName={detail.last_name}
                role="student"
                size="lg"
              />
              <div className="min-w-0 flex-1">
                <p className="font-display text-xl font-semibold text-ink">{fullName(detail)}</p>
                <p className="text-sm text-ink-muted">{detail.email}</p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  <Badge tone={detail.email_verified ? 'success' : 'warning'}>{detail.email_verified ? 'Email verified' : 'Email unverified'}</Badge>
                  <Badge tone="neutral" dot={false}>
                    STU-{String(detail.student_id).padStart(4, '0')}
                  </Badge>
                </div>
              </div>
              <div className="rounded-lg border border-cream-200 bg-white px-3 py-2 text-right">
                <p className="text-[10px] uppercase tracking-wider text-ink-faint">Loans</p>
                <p className="text-sm font-semibold text-ink">
                  {detail.active_count} / {detail.max_loan}
                </p>
              </div>
            </div>

            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
              <div className="rounded-xl border border-cream-200 p-3">
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
                  Contact
                </dt>
                <dd className="mt-1 text-ink-soft">{detail.contact_number || '—'}</dd>
              </div>
              <div className="rounded-xl border border-cream-200 p-3">
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
                  Unpaid fines
                </dt>
                <dd className={Number(detail.unpaid_total) > 0 ? 'mt-1 font-semibold text-red-600' : 'mt-1 text-ink-soft'}>
                  {peso(detail.unpaid_total)}
                </dd>
              </div>
              <div className="rounded-xl border border-cream-200 p-3">
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
                  Total borrows
                </dt>
                <dd className="mt-1 text-ink-soft">{detail.total_borrows}</dd>
              </div>
            </dl>

            <section>
              <div className="mb-2 flex items-center gap-2">
                <BookOpen size={16} className="text-forest-700" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-ink">Recent borrowing</h3>
              </div>
               {borrowLoading ? <p role="status" className="text-sm text-ink-muted">Loading borrowing history…</p> : null}
               {borrowError ? <p role="alert" className="text-sm text-red-700">Could not load borrowing history: {borrowError}{' '}
                 <Button size="sm" variant="secondary" onClick={() => setSelected({ ...selected })}>Retry</Button>
               </p> : null}
               {borrowPage?.studentId === selected.student_id ? (
                 <>
                   <p className="text-xs text-ink-faint">{borrowPage.items.length} of {borrowPage.total} borrowing records loaded.</p>
                   {borrowPage.items.length ? <ul className="mt-2 divide-y divide-cream-200 rounded-xl border border-cream-200">
                     {borrowPage.items.map((row) => <li key={row.borrow_id} className="px-3.5 py-3 text-sm">
                       <span className="font-medium text-ink">{row.book.title}</span>
                       <span className="block text-xs text-ink-muted">
                         {row.status} · requested {formatManilaDate(row.request_date)}
                         {row.due_date ? ` · due ${formatManilaDate(row.due_date)}` : ''}
                       </span>
                     </li>)}
                   </ul> : <p className="text-sm text-ink-muted">No borrowing history yet.</p>}
                   {borrowPage.items.length < borrowPage.total ? (
                     <Button size="sm" variant="secondary" loading={borrowMore} onClick={loadStudentBorrows}>Load more borrowing history</Button>
                   ) : null}
                 </>
               ) : null}
            </section>

            <section>
              <div className="mb-2 flex items-center gap-2">
                <ReceiptText size={16} className="text-brass-700" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-ink">Fines</h3>
              </div>
              {fineLoading ? <p role="status" className="text-sm text-ink-muted">Loading fine history…</p> : null}
              {fineError ? <p role="alert" className="text-sm text-red-700">Could not load fine history: {fineError}{' '}
                <Button size="sm" variant="secondary" onClick={() => setSelected({ ...selected })}>Retry</Button>
              </p> : null}
              {finePage?.studentId === selected.student_id ? <>
                <p className="text-xs text-ink-faint">{finePage.items.length} of {finePage.total} recorded fines loaded.
                  {' '}Unpaid total: {pesoFine(finePage.recorded_totals.unpaid)}.
                </p>
                {finePage.items.length ? <ul className="mt-2 divide-y divide-cream-200 rounded-xl border border-cream-200">
                  {finePage.items.map((fine) => <li key={fine.fine_id} className="px-3.5 py-3 text-sm text-ink">
                    {fine.reason} · {fine.book?.title || 'Library charge'} · {pesoFine(fine.amount)} · {fine.status}
                    <span className="block text-xs text-ink-muted">Issued {fineDate(fine.issued_date)}</span>
                  </li>)}
                </ul> : <p className="text-sm text-ink-muted">No recorded fines.</p>}
                {finePage.items.length < finePage.total ? <Button variant="secondary" size="sm"
                  loading={fineMore} onClick={loadStudentFines}>Load more fine history</Button> : null}
              </> : null}
            </section>

            <div className="flex items-start gap-2.5 rounded-xl border border-cream-200 bg-cream-50 p-3.5 text-xs leading-relaxed text-ink-muted">
              <UserRound size={15} className="mt-0.5 shrink-0 text-ink-faint" aria-hidden="true" />
              Students cannot be deleted from this screen. Contact the super librarian if an account
              needs to be reviewed.
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  )
}
