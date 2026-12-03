import { useEffect, useRef, useState } from 'react'
import {
  KeyRound,
  Pencil,
  SearchX,
  ShieldCheck,
  Trash2,
  UserPlus,
  Users,
} from 'lucide-react'
import { useToast } from '../../context/ToastContext'
import {
  createLibrarian, deactivateLibrarian, getLibrarian, listLibrarians, updateLibrarian,
} from '../../lib/librarianRequests'
import { formatDate, fullName } from '../../lib/format'
import PageHeader from '../../components/ui/PageHeader'
import Button from '../../components/ui/Button'
import Badge from '../../components/ui/Badge'
import Avatar from '../../components/ui/Avatar'
import Modal from '../../components/ui/Modal'
import ConfirmDialog from '../../components/ui/ConfirmDialog'
import Input from '../../components/ui/Input'
import PasswordInput from '../../components/ui/PasswordInput'
import SearchInput from '../../components/ui/SearchInput'
import EmptyState from '../../components/ui/EmptyState'

const emptyForm = {
  firstName: '',
  lastName: '',
  email: '',
  password: '',
  confirmPassword: '',
}

export function summarizeLoadedLibrarians(librarians) {
  return {
    pending: librarians.filter((item) => item.must_change_password).length,
    processedLoans: librarians.reduce((sum, item) => sum + item.processed_loan_count, 0),
  }
}

export default function ManageLibrarians() {
  const { notify } = useToast()
  const [page, setPage] = useState(null)
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [moreLoading, setMoreLoading] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [retry, setRetry] = useState(0)
  const [writeNotice, setWriteNotice] = useState('')
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [form, setForm] = useState(emptyForm)
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deactivating, setDeactivating] = useState(false)
  const generation = useRef(0)
  const moreController = useRef(null)
  const detailRequest = useRef(0)
  const detailController = useRef(null)
  const writing = useRef(false)
  const search = query.trim()
  const currentPage = page?.search === search ? page : null
  const librarians = currentPage?.items || []
  const total = currentPage?.total ?? 0
  const { pending, processedLoans } = summarizeLoadedLibrarians(librarians)

  useEffect(() => {
    const request = ++generation.current
    const controller = new AbortController()
    setLoading(true)
    setLoadError('')
    listLibrarians({ q: search, signal: controller.signal }).then((result) => {
      if (generation.current === request) {
        setPage({ ...result, search })
        setWriteNotice('')
      }
    }).catch((failure) => {
      if (generation.current === request && failure.name !== 'AbortError') setLoadError(failure.message)
    }).finally(() => {
      if (generation.current === request) setLoading(false)
    })
    return () => { generation.current++; controller.abort(); moreController.current?.abort(); detailController.current?.abort() }
  }, [search, retry])

  function refreshDirectory() {
    generation.current++
    moreController.current?.abort()
    moreController.current = null
    setMoreLoading(false)
    setPage(null)
    setLoading(true)
    setLoadError('')
    setRetry((n) => n + 1)
  }

  function changeSearch(value) {
    if (value.trim() !== search) {
      generation.current++
      moreController.current?.abort()
      moreController.current = null
      setMoreLoading(false)
      setPage(null)
      setLoading(true)
      setLoadError('')
    }
    setQuery(value)
  }

  async function loadMore() {
    if (!currentPage || moreController.current || librarians.length >= total) return
    const request = generation.current
    const controller = new AbortController()
    moreController.current = controller
    setMoreLoading(true)
    setLoadError('')
    try {
      const next = await listLibrarians({ q: search, offset: librarians.length, signal: controller.signal })
      if (generation.current === request && !controller.signal.aborted) {
        setPage((previous) => previous?.search === search
          ? { ...previous, items: [...previous.items, ...next.items], total: next.total } : previous)
      }
    } catch (failure) {
      if (generation.current === request && failure.name !== 'AbortError') setLoadError(failure.message)
    } finally {
      if (moreController.current === controller) moreController.current = null
      if (generation.current === request) setMoreLoading(false)
    }
  }

  const openCreate = () => {
    detailRequest.current++
    detailController.current?.abort()
    setDetailLoading(false)
    setEditing(null)
    setForm(emptyForm)
    setFormError('')
    setModalOpen(true)
  }

  const openEdit = async (librarian) => {
    detailController.current?.abort()
    const request = ++detailRequest.current
    const controller = new AbortController()
    detailController.current = controller
    setDetailLoading(true)
    setEditing(null)
    setFormError('')
    try {
      const detail = await getLibrarian(librarian.librarian_id, { signal: controller.signal })
      if (detailRequest.current !== request || controller.signal.aborted) return
      if (detail.role !== 'Librarian' || !detail.is_active) throw new Error('This account is not an active Librarian.')
      setEditing(detail)
      setForm({
        firstName: detail.first_name, lastName: detail.last_name, email: detail.email,
        password: '', confirmPassword: '',
      })
      setModalOpen(true)
    } catch (failure) {
      if (detailRequest.current === request && failure.name !== 'AbortError') notify(failure.message, 'error')
    } finally {
      if (detailRequest.current === request) setDetailLoading(false)
    }
  }

  const closeModal = () => {
    if (saving) return
    detailRequest.current++
    detailController.current?.abort()
    setModalOpen(false)
    setEditing(null)
    setForm(emptyForm)
    setFormError('')
  }

  const update = (field, value) => {
    setForm((current) => ({ ...current, [field]: value }))
    if (formError) setFormError('')
  }
  const saveLibrarian = async (operation, message) => {
    if (writing.current) return
    writing.current = true
    setFormError('')
    setSaving(true)
    try {
      await operation()
      notify(message, 'success')
      setModalOpen(false)
      setEditing(null)
      setForm(emptyForm)
      setWriteNotice('Account change saved. Refresh the directory to confirm the latest records.')
      refreshDirectory()
    } catch (error) {
      setFormError(error.message)
    } finally {
      writing.current = false
      setSaving(false)
    }
  }

  const handleCreateLibrarian = () => {
    saveLibrarian(
      () => createLibrarian(form),
      'Librarian account created. They must set a new password on first sign-in.',
    )
  }

  const handleUpdateLibrarian = () => {
    if (!editing) return
    saveLibrarian(
      () => updateLibrarian(editing.librarian_id, form),
      form.password
        ? 'Librarian updated. The new password must be changed at their next sign-in.'
        : 'Librarian account updated.',
    )
  }

  const handleSubmit = () => {
    if (editing) handleUpdateLibrarian()
    else handleCreateLibrarian()
  }

  const handleDeactivateLibrarian = async () => {
    if (!deleteTarget || writing.current) return
    writing.current = true
    setDeactivating(true)
    try {
      await deactivateLibrarian(deleteTarget.librarian_id)
      notify(`${fullName(deleteTarget)}'s access was revoked.`, 'success')
      setDeleteTarget(null)
      setWriteNotice('Account deactivated. Refresh the directory to confirm the latest records.')
      refreshDirectory()
    } catch (error) {
      notify(error.message, 'error')
    } finally {
      writing.current = false
      setDeactivating(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Administration"
        title="Librarian Accounts"
        description="Create, edit and deactivate regular Librarian accounts. Superlibrarian accounts are separate and cannot be managed from here."
        actions={
          <Button onClick={openCreate}>
            <UserPlus size={16} />
            Add librarian
          </Button>
        }
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ['Active librarian accounts (search)', currentPage ? total : '—', Users, 'text-ink'],
          ['Loaded active', currentPage ? librarians.length : '—', ShieldCheck, 'text-forest-700'],
          ['Loaded password pending', currentPage ? pending : '—', KeyRound, 'text-brass-700'],
          ['Loaded loans processed', currentPage ? processedLoans : '—', ShieldCheck, 'text-ink'],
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
          placeholder="Search by name, email or ID…"
          aria-label="Search librarians"
          className="max-w-xl"
        />
        <p className="mt-3 text-xs text-ink-faint" aria-live="polite">
          {loading && !currentPage ? 'Loading librarians…' : `${librarians.length} of ${total} matching active librarians loaded.`}
        </p>
        {detailLoading ? <p role="status" className="mt-2 text-xs text-ink-muted">Loading librarian details…</p> : null}
      </div>

      {loadError ? (
        <div role="alert" className="card p-4 text-sm text-red-700">
          Could not refresh the directory: {loadError}{' '}
          <Button variant="secondary" size="sm" onClick={refreshDirectory}>Retry directory load</Button>
        </div>
      ) : null}
      {writeNotice && loadError ? <p role="status" className="text-sm text-ink-muted">{writeNotice} Retrying only reads; do not repeat the account change.</p> : null}
      {librarians.length ? (
        <>
          <div className="table-wrap hidden md:block">
            <table className="table-base">
              <thead>
                <tr>
                  <th scope="col">Librarian</th>
                  <th scope="col">Loans processed</th>
                  <th scope="col">Account status</th>
                  <th scope="col">Created</th>
                  <th scope="col" className="text-right">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody>
                {librarians.map((librarian) => (
                  <tr key={librarian.librarian_id}>
                    <td>
                      <div className="flex items-center gap-3">
                        <Avatar
                          firstName={librarian.first_name}
                          lastName={librarian.last_name}
                          role="librarian"
                          size="sm"
                        />
                        <div className="min-w-0">
                          <p className="font-medium text-ink">{fullName(librarian)}</p>
                          <p className="truncate text-xs text-ink-faint">
                            {librarian.email}
                          </p>
                        </div>
                      </div>
                    </td>
                    <td className="text-sm">
                      <span className="font-semibold text-ink">
                         {librarian.processed_loan_count}
                      </span>
                    </td>
                    <td>
                      <Badge tone={librarian.must_change_password ? 'warning' : 'success'}>
                        {librarian.must_change_password ? 'Initial password' : 'Active'}
                      </Badge>
                    </td>
                    <td className="whitespace-nowrap text-xs">
                      {formatDate(librarian.created_at)}
                    </td>
                    <td>
                      <div className="flex items-center justify-end gap-1">
                        <button
                          type="button"
                          onClick={() => openEdit(librarian)}
                          disabled={saving || deactivating}
                          className="flex h-9 w-9 cursor-pointer items-center justify-center rounded-lg text-ink-faint transition-colors hover:bg-cream-100 hover:text-ink"
                          aria-label={`Edit ${fullName(librarian)}`}
                          title="Edit account"
                        >
                          <Pencil size={15} />
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(librarian)}
                          disabled={saving || deactivating}
                          className="flex h-9 w-9 items-center justify-center rounded-lg text-ink-faint transition-colors hover:bg-cream-100 hover:text-red-700 disabled:cursor-not-allowed disabled:opacity-55"
                          aria-label={`Deactivate ${fullName(librarian)}`}
                          title="Deactivate account"
                        >
                          <Trash2 size={15} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <ul className="space-y-3 md:hidden">
            {librarians.map((librarian) => (
              <li key={librarian.librarian_id} className="card p-4">
                <div className="flex items-start gap-3">
                  <Avatar
                    firstName={librarian.first_name}
                    lastName={librarian.last_name}
                    role="librarian"
                  />
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-ink">{fullName(librarian)}</p>
                    <p className="truncate text-xs text-ink-faint">{librarian.email}</p>
                    <p className="mt-1 text-[11px] text-ink-muted">
                      {librarian.processed_loan_count} loans processed
                    </p>
                  </div>
                  <Badge tone={librarian.must_change_password ? 'warning' : 'success'}>
                    {librarian.must_change_password ? 'Initial' : 'Active'}
                  </Badge>
                </div>
                <div className="mt-3 flex gap-2">
                  <Button size="sm" variant="secondary" onClick={() => openEdit(librarian)} disabled={saving || deactivating}>
                    <Pencil size={13} />
                    Edit
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setDeleteTarget(librarian)} disabled={saving || deactivating}>
                    <Trash2 size={13} />
                    Deactivate
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </>
      ) : !loading && !loadError ? (
        <div className="card">
          <EmptyState
            icon={query ? SearchX : Users}
            title={query ? 'No librarians match' : 'No librarian accounts'}
            description={
              query
                ? 'Try a different name, email or ID.'
                : 'Add a librarian so the circulation desk can operate.'
            }
            action={
              query ? (
                <Button variant="secondary" onClick={() => setQuery('')}>
                  Clear search
                </Button>
              ) : (
                <Button onClick={openCreate}>
                  <UserPlus size={16} />
                  Add the first librarian
                </Button>
              )
            }
          />
        </div>
      ) : null}

      {currentPage && librarians.length < total ? (
        <div className="flex justify-center">
          <Button variant="secondary" onClick={loadMore} loading={moreLoading}>Load more</Button>
        </div>
      ) : null}

      <div className="flex items-start gap-3 rounded-2xl border border-cream-300 bg-cream-50 p-4 text-sm text-ink-muted">
        <ShieldCheck size={18} className="mt-0.5 shrink-0 text-forest-600" aria-hidden="true" />
        <p>
          Deactivation revokes account access while historical records are preserved. Reactivation is currently unsupported.
          New accounts must replace their initial password on first sign-in.
        </p>
      </div>

      <Modal
        open={modalOpen}
        onClose={closeModal}
        size="lg"
        title={editing ? 'Edit librarian account' : 'Add a librarian'}
        description={
          editing
            ? `${editing.email} · created ${formatDate(editing.created_at)}`
            : 'The librarian signs in with this email and initial password, then must choose a new password.'
        }
        footer={
          <>
            <Button variant="secondary" onClick={closeModal} disabled={saving}>
              Cancel
            </Button>
            <Button onClick={handleSubmit} loading={saving}>
              {editing ? 'Save changes' : 'Create account'}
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

          <div className="grid gap-4 sm:grid-cols-2">
            <Input
              label="First name"
              value={form.firstName}
              onChange={(event) => update('firstName', event.target.value)}
              required
            />
            <Input
              label="Last name"
              value={form.lastName}
              onChange={(event) => update('lastName', event.target.value)}
              required
            />
          </div>

          <Input
            label="Library email"
            type="email"
            placeholder="name@school.edu"
            value={form.email}
            onChange={(event) => update('email', event.target.value)}
            hint="This is the sign-in email and must be unique across every account."
            required
          />

          <div className="grid gap-4 sm:grid-cols-2">
            <PasswordInput
              label={editing ? 'New password (optional)' : 'Initial password'}
              autoComplete="new-password"
              placeholder={editing ? 'Leave blank to keep current' : 'At least 8 characters'}
              value={form.password}
              onChange={(event) => update('password', event.target.value)}
              hint={
                editing
                  ? 'Setting a password forces a change at next sign-in.'
                  : 'The librarian must change this after signing in.'
              }
              required={!editing}
            />
            <PasswordInput
              label="Confirm password"
              autoComplete="new-password"
              placeholder={editing ? 'Repeat if changing' : 'Repeat the password'}
              value={form.confirmPassword}
              onChange={(event) => update('confirmPassword', event.target.value)}
              required={!editing || Boolean(form.password)}
            />
          </div>

          {!editing ? (
            <div className="rounded-xl border border-brass-200 bg-brass-50 p-3.5 text-xs leading-relaxed text-brass-900">
              Share the initial password with the librarian privately. The account is active
              immediately, but the dashboard stays locked until they replace it.
            </div>
          ) : null}
        </div>
      </Modal>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onClose={() => { if (!deactivating) setDeleteTarget(null) }}
        onConfirm={handleDeactivateLibrarian}
        title={deleteTarget ? `Deactivate ${fullName(deleteTarget)}?` : 'Deactivate this account?'}
        description="Deactivation revokes account access and active sessions; historical records are preserved. Reactivation is currently unsupported."
        confirmLabel="Deactivate account"
        loading={deactivating}
        tone="danger"
      />
    </div>
  )
}
