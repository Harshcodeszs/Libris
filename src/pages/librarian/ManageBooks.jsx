import { useEffect, useRef, useState } from 'react'
import {
  BookPlus,
  Library,
  Pencil,
  SearchX,
  SlidersHorizontal,
  Trash2,
} from 'lucide-react'
import { useToast } from '../../context/ToastContext'
import { createBook, deleteBook, listBooks, updateBook } from '../../lib/bookRequests'
import { listStaffBorrows } from '../../lib/borrowRequests'
import { formatManilaDate } from '../../lib/borrowDates'
import { BOOK_STATUS, BOOK_STATUSES, CATEGORIES } from '../../lib/constants'
import PageHeader from '../../components/ui/PageHeader'
import Button from '../../components/ui/Button'
import Badge, { statusTone } from '../../components/ui/Badge'
import Modal from '../../components/ui/Modal'
import ConfirmDialog from '../../components/ui/ConfirmDialog'
import Input from '../../components/ui/Input'
import Select from '../../components/ui/Select'
import SearchInput from '../../components/ui/SearchInput'
import EmptyState from '../../components/ui/EmptyState'
import BookCover from '../../components/books/BookCover'

const emptyForm = { title: '', author: '', category: CATEGORIES[0], status: BOOK_STATUS.AVAILABLE }

export default function ManageBooks() {
  const { notify } = useToast()
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('all')
  const [status, setStatus] = useState('all')
  const [page, setPage] = useState({ key: '', items: [], total: 0, counts: { total: 0, available: 0, borrowed: 0, offShelf: 0 } })
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [retry, setRetry] = useState(0)
  const generation = useRef(0)
  const pageBusy = useRef(false)
  const busy = useRef(false)
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState(emptyForm)
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const key = JSON.stringify([query.trim().slice(0, 100), category, status])
  const current = page.key === key ? page : { key, items: [], total: 0, counts: { total: 0, available: 0, borrowed: 0, offShelf: 0 } }
  const { counts } = current
  const filtered = current.items
  const showLoading = loading || page.key !== key
  const borrowedIds = filtered.filter((book) => book.status === BOOK_STATUS.BORROWED)
    .map((book) => book.book_id).join(',')
  const [borrowers, setBorrowers] = useState({})
  const [borrowerError, setBorrowerError] = useState('')
  const [borrowerRetry, setBorrowerRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setBorrowers({})
    setBorrowerError('')
    if (!borrowedIds || showLoading) return () => controller.abort()
    Promise.all(borrowedIds.split(',').map(async (bookId) => {
      const page = await listStaffBorrows({ bookId: Number(bookId), status: 'active', limit: 1, signal: controller.signal })
      return [bookId, page.items[0] || null]
    })).then((pairs) => {
      if (!controller.signal.aborted) setBorrowers(Object.fromEntries(pairs))
    }).catch((failure) => {
      if (!controller.signal.aborted) setBorrowerError(failure.message)
    })
    return () => controller.abort()
  }, [borrowedIds, showLoading, retry, borrowerRetry])

  useEffect(() => {
    const controller = new AbortController()
    const request = ++generation.current
    setLoading(true)
    setLoadingMore(false)
    pageBusy.current = false
    setLoadError('')
    Promise.all([
      listBooks({ q: query.trim().slice(0, 100), category, status, limit: 20, offset: 0, signal: controller.signal }),
      listBooks({ limit: 1, offset: 0, signal: controller.signal }),
      ...BOOK_STATUSES.map((item) => listBooks({ status: item, limit: 1, offset: 0, signal: controller.signal })),
    ]).then(([books, all, available, borrowed, lost, damaged]) => {
      if (generation.current === request) {
        setPage({
          key, items: books.items, total: books.total,
          counts: { total: all.total, available: available.total, borrowed: borrowed.total, offShelf: lost.total + damaged.total },
        })
        setLoading(false)
      }
    }).catch((failure) => {
      if (generation.current === request && failure.name !== 'AbortError') {
        setLoadError(failure.message)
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
      const next = await listBooks({ q: query.trim().slice(0, 100), category, status, limit: 20, offset: filtered.length })
      if (generation.current === request) {
        setPage((previous) => previous.key === key
          ? { ...previous, items: [...previous.items, ...next.items], total: next.total }
          : previous)
      }
    } catch (failure) {
      if (generation.current === request) setLoadError(failure.message)
    } finally {
      if (generation.current === request) {
        pageBusy.current = false
        setLoadingMore(false)
      }
    }
  }

  const hasFilters = query.trim() || category !== 'all' || status !== 'all'

  const openCreate = () => {
    setEditing(null)
    setForm(emptyForm)
    setFormError('')
    setModalOpen(true)
  }

  const openEdit = (book) => {
    setEditing(book)
    setForm({
      title: book.title,
      author: book.author,
      category: book.category,
      status: book.status,
    })
    setFormError('')
    setModalOpen(true)
  }

  const closeModal = () => {
    if (saving) return
    setModalOpen(false)
    setEditing(null)
    setFormError('')
  }
  const saveBook = async (operation, message) => {
    if (busy.current) return
    busy.current = true
    setFormError('')
    setSaving(true)
    try {
      await operation()
      notify(message, 'success')
      setModalOpen(false)
      setEditing(null)
      setRetry((value) => value + 1)
    } catch (error) {
      setFormError(error.message)
    } finally {
      busy.current = false
      setSaving(false)
    }
  }

  // Create operation
  const handleCreateBook = () => {
    saveBook(() => createBook(form), `“${form.title}” added to the catalog.`)
  }

  // Update operation
  const handleUpdateBook = () => {
    if (!editing) return
    saveBook(() => updateBook(editing.book_id, form), `“${form.title}” updated.`)
  }

  const handleSubmit = (event) => {
    event.preventDefault()
    if (busy.current) return
    if (!form.title.trim() || !form.author.trim() || !form.category.trim()) {
      setFormError('Title, author, and category are required.')
      return
    }
    if (editing) handleUpdateBook()
    else handleCreateBook()
  }

  // Delete operation
  const handleDeleteBook = async () => {
    if (!deleteTarget || busy.current) return
    busy.current = true
    setDeleting(true)
    try {
      await deleteBook(deleteTarget.book_id)
      notify(`“${deleteTarget.title}” removed from the catalog.`, 'success')
      setDeleteTarget(null)
      setRetry((value) => value + 1)
    } catch (error) {
      notify(error.message, 'error')
    } finally {
      busy.current = false
      setDeleting(false)
    }
  }

  const updateForm = (field, value) => {
    setForm((current) => ({ ...current, [field]: value }))
    if (formError) setFormError('')
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Catalog"
        title="Manage Books"
        description="Each row is one physical copy. Copies with pending requests or active loans cannot be removed; on-loan status cannot be changed."
        actions={
          <Button onClick={openCreate}>
            <BookPlus size={16} />
            Add book
          </Button>
        }
      />
      {borrowerError ? <p role="alert" className="card p-4 text-sm text-red-700">
        Could not load borrower details: {borrowerError}{' '}
        <Button size="sm" variant="secondary" onClick={() => setBorrowerRetry((value) => value + 1)}>
          Retry borrower details
        </Button>
      </p> : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ['Total copies', counts.total, 'text-ink'],
          ['Available', counts.available, 'text-forest-700'],
          ['On loan', counts.borrowed, 'text-brass-700'],
          ['Lost / damaged', counts.offShelf, 'text-red-600'],
        ].map(([label, value, tone]) => (
          <div key={label} className="card px-4 py-3.5">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">{label}</p>
            <p className={`mt-1 font-display text-2xl font-semibold ${tone}`}>{value}</p>
          </div>
        ))}
      </div>

      <div className="card p-4 sm:p-5">
        <div className="grid gap-3 lg:grid-cols-[1.6fr_1fr_1fr_auto]">
          <SearchInput
            value={query}
            onChange={setQuery}
            placeholder="Search title or author…"
            aria-label="Search books"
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
            aria-label="Filter by status"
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
            className="h-[42px]"
            disabled={!hasFilters}
            onClick={() => {
              setQuery('')
              setCategory('all')
              setStatus('all')
            }}
          >
            <SlidersHorizontal size={15} />
            Clear
          </Button>
        </div>
        <p className="mt-3 text-xs text-ink-faint" aria-live="polite">
          Showing <span className="font-semibold text-ink-soft">{filtered.length}</span> of{' '}
          {current.total} copies.
        </p>
      </div>

      {showLoading ? (
        <p role="status" className="card p-5 text-sm text-ink-muted">Loading books…</p>
      ) : loadError && !filtered.length ? (
        <div role="alert" className="card p-5 text-sm text-red-700">
          Could not load books. {loadError}{' '}
          <Button variant="secondary" size="sm" onClick={() => setRetry((value) => value + 1)}>Try again</Button>
        </div>
      ) : filtered.length ? (
        <>
          <div className="table-wrap hidden md:block">
            <table className="table-base">
              <thead>
                <tr>
                  <th scope="col">Book</th>
                  <th scope="col">Category</th>
                  <th scope="col">Status</th>
                  <th scope="col">Copy status</th>
                  <th scope="col" className="text-right">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((book) => {
                  return (
                    <tr key={book.book_id}>
                      <td>
                        <div className="flex items-center gap-3">
                          <BookCover book={book} className="h-14 w-10" />
                          <div className="min-w-0">
                            <p className="max-w-[20rem] truncate font-medium text-ink">{book.title}</p>
                            <p className="max-w-[20rem] truncate text-xs text-ink-faint">
                              {book.author} · BK-{String(book.book_id).padStart(4, '0')}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td>
                        <Badge tone="neutral" dot={false}>
                          {book.category}
                        </Badge>
                      </td>
                      <td>
                        <Badge tone={statusTone(book.status)}>{book.status}</Badge>
                      </td>
                      <td className="text-xs text-ink-muted">
                         {book.status === BOOK_STATUS.BORROWED
                           ? borrowers[book.book_id]
                             ? `${borrowers[book.book_id].student.first_name} ${borrowers[book.book_id].student.last_name} · due ${formatManilaDate(borrowers[book.book_id].due_date)}`
                             : borrowerError ? 'On loan · borrower details unavailable' : 'On loan · borrower details loading'
                           : book.status === BOOK_STATUS.AVAILABLE ? 'On shelf' : 'Off shelf'}
                      </td>
                      <td>
                        <div className="flex items-center justify-end gap-1">
                          <button
                            type="button"
                            onClick={() => openEdit(book)}
                            className="flex h-9 w-9 cursor-pointer items-center justify-center rounded-lg text-ink-faint transition-colors hover:bg-cream-100 hover:text-ink"
                            aria-label={`Edit ${book.title}`}
                            title="Edit"
                          >
                            <Pencil size={15} />
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(book)}
                            className="flex h-9 w-9 cursor-pointer items-center justify-center rounded-lg text-ink-faint transition-colors hover:bg-red-50 hover:text-red-600"
                            aria-label={`Delete ${book.title}`}
                            title="Delete"
                          >
                            <Trash2 size={15} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <ul className="space-y-3 md:hidden">
            {filtered.map((book) => {
              return (
                <li key={book.book_id} className="card flex gap-3 p-3.5">
                  <BookCover book={book} className="h-24 w-[68px]" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate font-medium text-ink">{book.title}</p>
                        <p className="truncate text-xs text-ink-faint">{book.author}</p>
                      </div>
                      <Badge tone={statusTone(book.status)}>{book.status}</Badge>
                    </div>
                    <p className="mt-1 text-[11px] text-ink-faint">{book.category}</p>
                    <p className="mt-1 text-[11px] text-ink-muted">
                       Copy status: {book.status === BOOK_STATUS.BORROWED
                         ? borrowers[book.book_id]
                           ? `${borrowers[book.book_id].student.first_name} ${borrowers[book.book_id].student.last_name} · due ${formatManilaDate(borrowers[book.book_id].due_date)}`
                           : borrowerError ? 'On loan · borrower details unavailable' : 'On loan · borrower details loading'
                         : book.status === BOOK_STATUS.AVAILABLE ? 'On shelf' : 'Off shelf'}
                    </p>
                    <div className="mt-2 flex gap-1">
                      <Button size="sm" variant="secondary" onClick={() => openEdit(book)}>
                        <Pencil size={13} />
                        Edit
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setDeleteTarget(book)}>
                        <Trash2 size={13} />
                        Delete
                      </Button>
                    </div>
                  </div>
                </li>
              )
            })}
          </ul>
        </>
      ) : (
        <div className="card">
          <EmptyState
            icon={hasFilters ? SearchX : Library}
            title={hasFilters ? 'No copies match' : 'No books yet'}
            description={
              hasFilters
                ? 'Try another search term or clear the filters.'
                : 'Add the first title to start building the catalog.'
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
                  Clear filters
                </Button>
              ) : (
                <Button onClick={openCreate}>
                  <BookPlus size={16} />
                  Add the first book
                </Button>
              )
            }
          />
        </div>
      )}
      {!showLoading && !loadError && filtered.length < current.total ? (
        <div className="flex justify-center">
          <Button variant="secondary" onClick={loadMore} loading={loadingMore} disabled={loadingMore}>Load more</Button>
        </div>
      ) : null}
      {loadError && filtered.length ? (
        <p role="alert" className="text-sm text-red-700">Could not load more books. {loadError}{' '}
          <Button variant="secondary" size="sm" onClick={() => { setLoadError(''); loadMore() }}>Try again</Button>
        </p>
      ) : null}

      <Modal
        open={modalOpen}
        onClose={closeModal}
        title={editing ? 'Edit book' : 'Add a book'}
        description={
          editing
            ? 'Update this copy. Changing status is blocked while it is on loan.'
            : 'Each entry represents one physical copy on the shelf.'
        }
        footer={
          <>
            <Button variant="secondary" onClick={closeModal} disabled={saving}>
              Cancel
            </Button>
            <Button onClick={handleSubmit} loading={saving} disabled={saving}>
              {editing ? 'Save changes' : 'Add to catalog'}
            </Button>
          </>
        }
      >
        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          {formError ? (
            <div
              role="alert"
              className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
            >
              {formError}
            </div>
          ) : null}

          <Input
            label="Title"
            placeholder="e.g. The Great Gatsby"
            value={form.title}
            onChange={(event) => updateForm('title', event.target.value)}
            required
          />
          <Input
            label="Author"
            placeholder="e.g. F. Scott Fitzgerald"
            value={form.author}
            onChange={(event) => updateForm('author', event.target.value)}
            required
          />
          <div className="grid gap-4 sm:grid-cols-2">
            <Select
              label="Category"
              value={form.category}
              onChange={(event) => updateForm('category', event.target.value)}
              required
            >
              {CATEGORIES.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </Select>
            <Select
              label="Copy status"
              value={form.status}
              onChange={(event) => updateForm('status', event.target.value)}
              hint={editing ? 'On-loan copies cannot change status.' : 'New copies are usually available.'}
              required
            >
              {BOOK_STATUSES.filter(
                (item) => editing || item !== BOOK_STATUS.BORROWED,
              ).map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </Select>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onClose={() => { if (!busy.current) setDeleteTarget(null) }}
        onConfirm={handleDeleteBook}
        loading={deleting}
        title={deleteTarget ? `Delete “${deleteTarget.title}”?` : 'Delete this book?'}
        description="The copy disappears from the catalog. Past borrow records are kept for reporting. Resolve pending requests or active loans before deleting."
        confirmLabel="Delete book"
        tone="danger"
      />
    </div>
  )
}
