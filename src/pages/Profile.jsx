import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  BookMarked,
  CalendarDays,
  KeyRound,
  MailCheck,
  RotateCcw,
  ShieldCheck,
  UserRound,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { ROLE, ROLE_LABEL } from '../lib/constants'
import { formatDate, peso } from '../lib/format'
import { updateMyStudent, validateStudentProfile } from '../lib/studentRequests'
import PageHeader from '../components/ui/PageHeader'
import Avatar from '../components/ui/Avatar'
import Badge from '../components/ui/Badge'
import Button from '../components/ui/Button'
import Input from '../components/ui/Input'

export async function refreshSavedProfile(refreshProfile) {
  try {
    const updated = await refreshProfile()
    if (!updated) throw new Error('Could not refresh your profile')
    return { refreshed: true }
  } catch (failure) {
    return { refreshed: false, error: failure.message }
  }
}

export async function submitStudentProfile(form, refreshProfile, onSaved = () => {}) {
  const values = validateStudentProfile(form)
  await updateMyStudent(values)
  onSaved()
  return refreshSavedProfile(refreshProfile)
}

export default function Profile() {
  const { user, refreshProfile } = useAuth()
  const isStudent = user.role === ROLE.STUDENT
  const [form, setForm] = useState({
    first_name: user.firstName, last_name: user.lastName, contact_number: user.contactNumber || '',
  })
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)
  const [needsRefresh, setNeedsRefresh] = useState(false)
  const busy = useRef(false)
  const refreshing = useRef(false)

  useEffect(() => {
    if (!needsRefresh && !busy.current) {
      setForm({ first_name: user.firstName, last_name: user.lastName, contact_number: user.contactNumber || '' })
    }
  }, [user, needsRefresh])

  function applyRefreshResult(result) {
    if (result.refreshed) {
      setNeedsRefresh(false)
      setNotice('Profile updated.')
      setError('')
    } else {
      setNeedsRefresh(true)
      setError(`Changes were saved, but your profile could not be refreshed: ${result.error}. Retry refresh; do not save again.`)
    }
  }

  async function syncProfile() {
    if (refreshing.current) return
    refreshing.current = true
    try {
      applyRefreshResult(await refreshSavedProfile(refreshProfile))
    } finally {
      refreshing.current = false
    }
  }

  async function saveProfile(event) {
    event.preventDefault()
    if (!isStudent || busy.current || needsRefresh) return
    setError('')
    setNotice('')
    busy.current = true
    setSaving(true)
    try {
      const result = await submitStudentProfile(form, refreshProfile, () => {
        refreshing.current = true
        setNeedsRefresh(true)
      })
      applyRefreshResult(result)
    } catch (failure) {
      setError(failure.status === 422 ? 'Check your names and 11-digit mobile number.' : `Could not save your profile: ${failure.message}`)
    } finally {
      busy.current = false
      refreshing.current = false
      setSaving(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Account"
        title="Profile and Settings"
        description={isStudent ? 'Your personal details are connected to the backend.' : 'Your identity is connected to the backend. Staff details are read-only here.'}
      />

      <div className="grid gap-6 lg:grid-cols-[0.85fr_1.4fr]">
        <div className="space-y-6">
          <section className="card overflow-hidden">
            <div className="h-24 bg-forest-950 paper-grain" aria-hidden="true" />
            <div className="px-5 pb-5">
              <div className="-mt-9 flex items-end justify-between">
                <Avatar
                  firstName={user.firstName}
                  lastName={user.lastName}
                  role={user.role}
                  size="lg"
                  className="ring-4 ring-white"
                />
                <Badge tone={user.role === ROLE.SUPER ? 'forest' : 'success'}>
                  {ROLE_LABEL[user.role]}
                </Badge>
              </div>
              <h2 className="mt-3 font-display text-2xl font-semibold text-ink">{user.name}</h2>
              <p className="mt-0.5 text-sm text-ink-muted">{user.email}</p>

              <div className="mt-4 space-y-2.5 border-t border-cream-200 pt-4 text-sm">
                <div className="flex items-center justify-between gap-3">
                  <span className="flex items-center gap-2 text-ink-muted">
                    <MailCheck size={15} className="text-ink-faint" />
                    Email status
                  </span>
                  {user.isVerified ? (
                    <Badge tone="success">Verified</Badge>
                  ) : (
                    <Badge tone="warning">Unverified</Badge>
                  )}
                </div>

                {user.role === ROLE.STUDENT ? (
                  <>
                    <div className="flex items-center justify-between gap-3">
                      <span className="flex items-center gap-2 text-ink-muted">
                        <BookMarked size={15} className="text-ink-faint" />
                        Active loans
                      </span>
                      <span className="font-medium text-ink">
                          {user.activeCount} / {user.maxLoan}
                      </span>
                    </div>
                    <div className="flex items-center justify-between gap-3">
                      <span className="flex items-center gap-2 text-ink-muted">
                        <CalendarDays size={15} className="text-ink-faint" />
                        Student ID
                      </span>
                      <span className="font-mono text-xs text-ink-soft">
                          STU-{String(user.id).padStart(4, '0')}
                      </span>
                    </div>
                    {user.createdAt ? (
                      <div className="flex items-center justify-between gap-3">
                        <span className="flex items-center gap-2 text-ink-muted">
                          <CalendarDays size={15} className="text-ink-faint" />
                          Member since
                        </span>
                        <span className="text-xs text-ink-soft">
                          {formatDate(user.createdAt)}
                        </span>
                      </div>
                    ) : null}
                    <div className="flex items-center justify-between gap-3">
                      <span className="flex items-center gap-2 text-ink-muted">
                        <ShieldCheck size={15} className="text-ink-faint" />
                        Outstanding
                      </span>
                      <span
                        className={
                          Number(user.unpaidTotal) > 0
                            ? 'text-sm font-semibold text-red-600'
                            : 'text-sm font-medium text-forest-700'
                        }
                      >
                        {peso(Number(user.unpaidTotal || 0))}
                      </span>
                    </div>
                  </>
                ) : user.role === ROLE.LIBRARIAN ? (
                  <>
                    <div className="flex items-center justify-between gap-3">
                      <span className="flex items-center gap-2 text-ink-muted">
                        <BookMarked size={15} className="text-ink-faint" />
                        Loans processed
                      </span>
                      <span className="font-medium text-ink">{user.processedLoanCount}</span>
                    </div>
                    <div className="flex items-center justify-between gap-3">
                      <span className="flex items-center gap-2 text-ink-muted">
                        <KeyRound size={15} className="text-ink-faint" />
                        Password
                      </span>
                      <Badge tone={user.mustChangePassword ? 'warning' : 'success'}>
                        {user.mustChangePassword ? 'Needs change' : 'Set'}
                      </Badge>
                    </div>
                  </>
                ) : null}
              </div>
            </div>
          </section>

          <section className="card p-5">
            <h2 className="section-title">Security</h2>
            <p className="mt-1 text-sm leading-relaxed text-ink-muted">
              Change your password regularly. New librarian accounts must replace their initial
              password before using the dashboard.
            </p>
            <Button as={Link} to="/change-password" variant="secondary" className="mt-4 w-full">
              <KeyRound size={16} />
              Change password
            </Button>
          </section>
        </div>

        <div className="space-y-6">
          <section className="card p-5 sm:p-6">
            <div className="flex items-center gap-2">
              <UserRound size={18} className="text-forest-700" aria-hidden="true" />
              <h2 className="section-title">Personal details</h2>
            </div>
            <p className="mt-1 text-sm text-ink-muted">
              {isStudent ? 'Update your name and mobile number. Your email stays the same.' : 'These details come from your backend profile. Staff profile editing is unavailable here.'}
            </p>

            <form className="mt-5 space-y-4" onSubmit={saveProfile}>
              <div className="grid gap-4 sm:grid-cols-2">
                <Input
                  label="First name"
                  value={isStudent ? form.first_name : user.firstName}
                  onChange={isStudent ? (event) => setForm((old) => ({ ...old, first_name: event.target.value })) : undefined}
                  disabled={!isStudent || saving || needsRefresh}
                  required
                />
                <Input
                  label="Last name"
                  value={isStudent ? form.last_name : user.lastName}
                  onChange={isStudent ? (event) => setForm((old) => ({ ...old, last_name: event.target.value })) : undefined}
                  disabled={!isStudent || saving || needsRefresh}
                  required
                />
              </div>

              <Input
                label="Email address"
                value={user.email}
                readOnly
                disabled
                hint="Email is your sign-in identity and cannot be changed here."
              />

              {user.role === ROLE.STUDENT ? (
                <Input
                  label="Contact number"
                  type="tel"
                  value={form.contact_number}
                  onChange={(event) => setForm((old) => ({ ...old, contact_number: event.target.value }))}
                  disabled={saving || needsRefresh}
                  hint="11-digit mobile number used by the library desk."
                  required
                />
              ) : null}

              {error ? <p role="alert" className="error-text">{error}</p> : null}
              {notice ? <p role="status" className="text-sm text-forest-700">{notice}</p> : null}
              {isStudent && needsRefresh ? (
                <Button onClick={syncProfile} type="button" variant="secondary">Retry profile refresh</Button>
              ) : isStudent ? (
                <Button type="submit" loading={saving}>Save changes</Button>
              ) : null}
            </form>
          </section>

          <section className="rounded-2xl border border-cream-300 bg-cream-50 p-5 sm:p-6">
            <div className="flex items-start gap-3">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-white text-brass-700 ring-1 ring-inset ring-brass-200">
                <RotateCcw size={16} aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="font-display text-lg font-semibold text-ink">Local data</h2>
                <p className="mt-1 text-sm leading-relaxed text-ink-muted">
                  Some library screens still use browser-local data and remain paused while integration is in progress.
                  Local data controls are unavailable here.
                </p>
                <Button
                  variant="secondary"
                  className="mt-3"
                  disabled
                >
                  <RotateCcw size={15} />
                  Clear local data
                </Button>
              </div>
            </div>
          </section>
        </div>
      </div>

    </div>
  )
}
