import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowUpRight,
  BookOpen,
  Library,
  SearchX,
  SlidersHorizontal,
} from 'lucide-react'
import { listBooks } from '../../lib/bookRequests'
import { requestBorrow } from '../../lib/borrowRequests'
import { useToast } from '../../context/ToastContext'
import { BOOK_STATUS, BOOK_STATUSES, CATEGORIES } from '../../lib/constants'
import Button from '../../components/ui/Button'
import Badge, { statusTone } from '../../components/ui/Badge'
import SearchInput from '../../components/ui/SearchInput'
import Select from '../../components/ui/Select'
import PageHeader from '../../components/ui/PageHeader'
import EmptyState from '../../components/ui/EmptyState'
import BookCover from '../../components/books/BookCover'

export default function Catalog() {
  const { notify } = useToast()
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('all')
  const [status, setStatus] = useState('all')
  const [retry, setRetry] = useState(0)
  const [page, setPage] = useState({ key: '', items: [], total: 0, catalogTotal: 0, available: 0 })
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState('')
  const generation = useRef(0)
  const pageBusy = useRef(false)
  const writing = useRef(false)
  const [requestingId, setRequestingId] = useState(null)
  const [requestedIds, setRequestedIds] = useState(() => new Set())
  const key = JSON.stringify([query.trim().slice(0, 100), category, status])
  const current = page.key === key ? page : { key, items: [], total: 0, catalogTotal: 0, available: 0 }
  const filtered = current.items
  const showLoading = loading || page.key !== key

  useEffect(() => {
    const controller = new AbortController()
    const request = ++generation.current
    const filters = { q: query.trim().slice(0, 100), category, status }
    setLoading(true)
    setError('')
    setLoadingMore(false)
    pageBusy.current = false
    Promise.all([
      listBooks({ ...filters, limit: 20, offset: 0, signal: controller.signal }),
      listBooks({ limit: 1, offset: 0, signal: controller.signal }),
      listBooks({ status: BOOK_STATUS.AVAILABLE, limit: 1, offset: 0, signal: controller.signal }),
    ]).then(([books, all, available]) => {
      if (generation.current === request) {
        setPage({ key, items: books.items, total: books.total, catalogTotal: all.total, available: available.total })
        setLoading(false)
      }
    }).catch((failure) => {
      if (generation.current === request && failure.name !== 'AbortError') {
        setError(failure.message)
        setLoading(false)
      }
    })
    return () => { controller.abort(); generation.current += 1 }
  }, [key, retry])

  const loadMore = async () => {
    if (pageBusy.current || showLoading || filtered.length >= current.total) return
    pageBusy.current = true
    const request = generation.current
    setLoadingMore(true)
    try {
      const next = await listBooks({
        q: query.trim().slice(0, 100), category, status, limit: 20, offset: filtered.length,
      })
      if (generation.current === request) {
        setPage((previous) => previous.key === key
          ? { ...previous, items: [...previous.items, ...next.items], total: next.total }
          : previous)
      }
    } catch (failure) {
      if (generation.current === request) setError(failure.message)
    } finally {
      if (generation.current === request) {
        pageBusy.current = false
        setLoadingMore(false)
      }
    }
  }

  const hasFilters = query.trim() || category !== 'all' || status !== 'all'

  async function requestCopy(bookId) {
    if (writing.current) return
    writing.current = true
    setRequestingId(bookId)
    try {
      await requestBorrow(bookId)
      setRequestedIds((previous) => new Set(previous).add(bookId))
      notify('Request sent. Track its status in Borrowing History.', 'success')
      setRetry((value) => value + 1) // Read fresh availability after a mutation.
    } catch (failure) {
      if (failure.status === 0) setRequestedIds((previous) => new Set(previous).add(bookId))
      notify(failure.message, 'error')
      setRetry((value) => value + 1) // A network failure may hide a successful write.
    } finally {
      writing.current = false
      setRequestingId(null)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Catalog"
        title="Browse the Collection"
        description={showLoading ? 'Each listing is a single physical copy.' : `${current.catalogTotal} copies in the collection, ${current.available} available right now. Each listing is a single physical copy.`}
        actions={
          <div className="rounded-xl border border-cream-300 bg-white px-3.5 py-2 text-xs text-ink-muted shadow-sm">
             Requests are reviewed by the library desk. Pending requests do not reserve copies.
          </div>
        }
      />

      <div className="card p-4 sm:p-5">
        <div className="grid gap-3 lg:grid-cols-[1.6fr_1fr_1fr_auto]">
          <SearchInput
            value={query}
            onChange={setQuery}
            placeholder="Search by title, author or category…"
            aria-label="Search the catalog"
          />

          <Select
            aria-label="Filter by category"
            value={category}
            onChange={(event) => setCategory(event.target.value)}
            className="h-[42px]"
          >
            <option value="all">All categories</option>
            {CATEGORIES.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </Select>

          <Select
            aria-label="Filter by availability"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            className="h-[42px]"
          >
            <option value="all">Any status</option>
            {BOOK_STATUSES.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </Select>

          <Button
            variant="ghost"
            onClick={() => {
              setQuery('')
              setCategory('all')
              setStatus('all')
            }}
            disabled={!hasFilters}
            className="h-[42px]"
          >
            <SlidersHorizontal size={15} />
            Clear
          </Button>
        </div>

        <p className="mt-3 text-xs text-ink-faint" aria-live="polite">
          Showing <span className="font-semibold text-ink-soft">{filtered.length}</span> of{' '}
          <span className="font-semibold text-ink-soft">{current.total}</span> copies
          {hasFilters ? ' matching your filters' : ''}.
        </p>
      </div>

      {showLoading ? (
        <p role="status" className="card p-5 text-sm text-ink-muted">Loading books…</p>
      ) : error && !filtered.length ? (
        <div role="alert" className="card p-5 text-sm text-red-700">
          Could not load the catalog. {error}{' '}
          <Button variant="secondary" size="sm" onClick={() => setRetry((value) => value + 1)}>Try again</Button>
        </div>
      ) : filtered.length ? (
        <div className="grid gap-4 sm:grid-cols-2 2xl:grid-cols-3">
          {filtered.map((book) => {
            const unavailable = book.status !== BOOK_STATUS.AVAILABLE
            return (
              <article key={book.book_id} className="card card-hover flex gap-3.5 p-3.5">
                <Link
                  to={`/catalog/${book.book_id}`}
                  className="cursor-pointer rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-forest-600 focus-visible:ring-offset-2"
                  aria-label={`Open ${book.title}`}
                >
                  <BookCover book={book} className="h-36 w-[98px]" />
                </Link>

                <div className="flex min-w-0 flex-1 flex-col">
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-brass-700">
                      {book.category}
                    </span>
                    <Badge tone={statusTone(book.status)}>{book.status}</Badge>
                  </div>

                  <Link
                    to={`/catalog/${book.book_id}`}
                    className="mt-1.5 line-clamp-2 cursor-pointer font-display text-base font-semibold leading-snug text-ink underline-offset-4 hover:text-forest-800 hover:underline"
                  >
                    {book.title}
                  </Link>
                  <p className="mt-0.5 truncate text-xs text-ink-faint">{book.author}</p>

                  <div className="mt-auto flex items-end justify-between gap-2 pt-3">
                    <Link
                      to={`/catalog/${book.book_id}`}
                      className="inline-flex items-center gap-1 text-xs font-medium text-ink-muted underline-offset-4 hover:text-forest-800 hover:underline"
                    >
                      Details
                      <ArrowUpRight size={12} />
                    </Link>

                     <Button size="sm" disabled={unavailable || requestingId !== null || requestedIds.has(book.book_id)}
                       loading={requestingId === book.book_id} onClick={() => requestCopy(book.book_id)}>
                       {unavailable ? 'Unavailable' : requestedIds.has(book.book_id) ? 'Check history' : 'Request copy'}
                     </Button>
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      ) : (
        <div className="card">
          <EmptyState
            icon={hasFilters ? SearchX : Library}
            title={hasFilters ? 'No titles match those filters' : 'The catalog is empty'}
            description={
              hasFilters
                ? 'Try a different search term, category or status.'
                : 'A librarian has not added any books yet. Check back soon.'
            }
            action={
              hasFilters ? (
                <Button
                  variant="secondary"
                  onClick={() => {
                    setQuery('')
                    setCategory('all')
                    setStatus('all')
                  }}
                >
                  Reset filters
                </Button>
              ) : (
                <Button as={Link} to="/student">
                  Back to dashboard
                </Button>
              )
            }
          />
        </div>
      )}

      {!showLoading && !error && filtered.length < current.total ? (
        <div className="flex justify-center">
          <Button variant="secondary" onClick={loadMore} loading={loadingMore} disabled={loadingMore}>
            Load more
          </Button>
        </div>
      ) : null}
      {error && filtered.length ? (
        <p role="alert" className="text-sm text-red-700">Could not load more books. {error}{' '}
          <Button variant="secondary" size="sm" onClick={() => { setError(''); loadMore() }}>Try again</Button>
        </p>
      ) : null}
      <div className="flex items-start gap-3 rounded-2xl border border-cream-300 bg-cream-50 p-4 text-sm text-ink-muted">
        <BookOpen size={18} className="mt-0.5 shrink-0 text-forest-600" aria-hidden="true" />
         <p>Request an available copy and track your request in Borrowing History. The 14-day loan begins only when staff approve it.</p>
      </div>
    </div>
  )
}
