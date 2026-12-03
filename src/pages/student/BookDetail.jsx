import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  ArrowLeft,
  BookOpen,
  CalendarDays,
  Copy,
  Library,
} from 'lucide-react'
import { getBook, listBooks } from '../../lib/bookRequests'
import { requestBorrow } from '../../lib/borrowRequests'
import { useToast } from '../../context/ToastContext'
import { BOOK_STATUS } from '../../lib/constants'
import { peso } from '../../lib/format'
import Button from '../../components/ui/Button'
import Badge, { statusTone } from '../../components/ui/Badge'
import BookCover from '../../components/books/BookCover'

export default function BookDetail() {
  const { notify } = useToast()
  const { id } = useParams()
  const [book, setBook] = useState(null)
  const [related, setRelated] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const writing = useRef(false)
  const [requesting, setRequesting] = useState(false)
  const [requestSent, setRequestSent] = useState(false)
  const [uncertain, setUncertain] = useState(false)

  useEffect(() => { setRequestSent(false); setUncertain(false) }, [id])

  async function requestCopy() {
    if (writing.current || requestSent || uncertain || book?.status !== BOOK_STATUS.AVAILABLE) return
    writing.current = true
    setRequesting(true)
    try {
      await requestBorrow(book.book_id)
      setRequestSent(true)
      notify('Request sent. Track its status in Borrowing History.', 'success')
    } catch (failure) {
      if (failure.status === 0) setUncertain(true)
      notify(failure.message, 'error')
    } finally {
      writing.current = false
      setRequesting(false)
      setRetry((value) => value + 1) // Refresh availability even when the outcome is uncertain.
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    setBook(null)
    setRelated([])
    setLoading(true)
    setError('')
    Promise.resolve().then(() => getBook(id, { signal: controller.signal })).then((item) => {
      if (controller.signal.aborted) return
      setBook(item)
      setLoading(false)
      return listBooks({
        category: item.category, status: BOOK_STATUS.AVAILABLE, limit: 4, offset: 0,
        signal: controller.signal,
      }).then((page) => {
        if (controller.signal.aborted) return
        setRelated(page.items.filter((entry) => entry.book_id !== item.book_id).slice(0, 3))
      }).catch(() => { /* Related suggestions are optional; the copy remains available. */ })
    }).catch((failure) => {
      if (!controller.signal.aborted) {
        setError(failure.status === 404 || failure instanceof TypeError ? 'not-found' : failure.message)
        setLoading(false)
      }
    })
    return () => controller.abort()
  }, [id, retry])

  if (loading || (book && book.book_id !== Number(id))) {
    return <p role="status" className="card p-5 text-sm text-ink-muted">Loading book…</p>
  }

  if (error === 'not-found') {
    return (
      <div className="mx-auto max-w-xl">
        <div className="card p-8 text-center">
          <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-cream-100 text-ink-faint">
            <Library size={24} aria-hidden="true" />
          </span>
          <h1 className="mt-4 font-display text-2xl font-semibold text-ink">Book not found</h1>
          <p className="mt-2 text-sm text-ink-muted">
            This title may have been removed from the catalog.
          </p>
          <Button as={Link} to="/catalog" className="mt-5">
            Back to the catalog
          </Button>
        </div>
      </div>
    )
  }

  if (error) {
    return <div role="alert" className="card p-6 text-sm text-red-700">
      Could not load this book. {error}{' '}
      <Button variant="secondary" size="sm" onClick={() => setRetry((value) => value + 1)}>Try again</Button>
    </div>
  }

  return (
    <div className="space-y-6">
      <Link
        to="/catalog"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-muted underline-offset-4 hover:text-forest-800 hover:underline"
      >
        <ArrowLeft size={15} />
        Back to catalog
      </Link>

      <div className="card overflow-hidden">
        <div className="grid gap-6 p-5 sm:p-6 md:grid-cols-[220px_1fr] lg:gap-8 lg:p-8">
          <div>
            <BookCover book={book} className="mx-auto aspect-[3/4] h-auto w-full max-w-[220px]" />
            <div className="mt-3 rounded-xl border border-cream-200 bg-cream-50 px-3 py-2.5 text-center">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
                Catalog ID
              </p>
              <p className="font-mono text-sm font-medium text-ink-soft">
                BK-{String(book.book_id).padStart(4, '0')}
              </p>
            </div>
          </div>

          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="warning" dot={false}>
                {book.category}
              </Badge>
              <Badge tone={statusTone(book.status)}>{book.status}</Badge>
            </div>

            <h1 className="mt-3 font-display text-3xl font-semibold leading-tight tracking-tight text-ink sm:text-4xl">
              {book.title}
            </h1>
            <p className="mt-1.5 text-base text-ink-muted">by {book.author}</p>

            <p className="mt-5 text-sm text-ink-muted">
               Requests are reviewed by staff. The loan and its server-assigned due date begin after approval.
            </p>

            <dl className="mt-6 grid grid-cols-2 gap-4 border-t border-cream-200 pt-5 sm:grid-cols-4">
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
                  Category
                </dt>
                <dd className="mt-1 text-sm font-medium text-ink">{book.category}</dd>
              </div>
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
                  Status
                </dt>
                <dd className="mt-1 text-sm font-medium text-ink">{book.status}</dd>
              </div>
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
                  Loan period
                </dt>
                <dd className="mt-1 text-sm font-medium text-ink">14 days</dd>
              </div>
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
                  Overdue rate
                </dt>
                <dd className="mt-1 text-sm font-medium text-ink">{peso(5)} / day</dd>
              </div>
            </dl>

            <div className="mt-5 flex flex-col gap-2 sm:flex-row">
               <Button size="lg" className="sm:min-w-[170px]" onClick={requestCopy}
                 loading={requesting} disabled={book.status !== BOOK_STATUS.AVAILABLE || requesting || requestSent || uncertain}>
                 <BookOpen size={17} />
                 {requestSent ? 'Request sent' : uncertain ? 'Check your requests' : book.status === BOOK_STATUS.AVAILABLE ? 'Request copy' : 'Not available'}
               </Button>
               {(requestSent || uncertain) ? <Button as={Link} to="/loans" variant="secondary" size="lg">View borrowing history</Button> : null}
              <Button as={Link} to="/catalog" variant="secondary" size="lg">
                <Library size={17} />
                Back to catalog
              </Button>
            </div>

          </div>
        </div>

        <div className="grid gap-4 border-t border-cream-200 bg-cream-50 px-5 py-4 sm:grid-cols-3 sm:px-8">
          {[
            [Copy, 'One physical copy', 'Each catalog entry represents a single book.'],
            [
              CalendarDays,
              'Approval required',
              'The 14-day loan starts when a librarian approves your request.',
            ],
            [BookOpen, 'Return at the desk', 'A librarian closes the loan and checks for fines.'],
          ].map(([Icon, title, body]) => (
            <div key={title} className="flex items-start gap-2.5">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white text-forest-700 ring-1 ring-inset ring-cream-300">
                <Icon size={15} aria-hidden="true" />
              </span>
              <div>
                <p className="text-xs font-semibold text-ink">{title}</p>
                <p className="mt-0.5 text-[11px] leading-relaxed text-ink-muted">{body}</p>
              </div>
            </div>
          ))}
        </div>
      </div>

      {related.length ? (
        <section>
          <h2 className="section-title">More in {book.category}</h2>
          <div className="mt-3 grid gap-4 sm:grid-cols-3">
            {related.map((item) => (
              <Link
                key={item.book_id}
                to={`/catalog/${item.book_id}`}
                className="card card-hover flex cursor-pointer items-center gap-3 p-3"
              >
                <BookCover book={item} className="h-20 w-14" />
                <div className="min-w-0">
                  <p className="line-clamp-2 font-display text-sm font-semibold text-ink">
                    {item.title}
                  </p>
                  <p className="mt-0.5 truncate text-xs text-ink-faint">{item.author}</p>
                </div>
              </Link>
            ))}
          </div>
        </section>
      ) : null}

    </div>
  )
}
