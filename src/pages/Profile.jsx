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
import PageHeader from '../components/ui/PageHeader'
import Avatar from '../components/ui/Avatar'
import Badge from '../components/ui/Badge'
import Button from '../components/ui/Button'
import Input from '../components/ui/Input'

export default function Profile() {
  const { user } = useAuth()

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Account"
        title="Profile and Settings"
        description="Your identity is connected to the backend. Personal details are read-only during authentication integration."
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
              These details come from your backend profile. Profile editing is unavailable during this phase.
            </p>

            <div className="mt-5 space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <Input
                  label="First name"
                  value={user.firstName}
                  disabled
                  required
                />
                <Input
                  label="Last name"
                  value={user.lastName}
                  disabled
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
                  value={user.contactNumber}
                  disabled
                  hint="11-digit mobile number used by the library desk."
                  required
                />
              ) : null}

            </div>
          </section>

          <section className="rounded-2xl border border-cream-300 bg-cream-50 p-5 sm:p-6">
            <div className="flex items-start gap-3">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-white text-brass-700 ring-1 ring-inset ring-brass-200">
                <RotateCcw size={16} aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="font-display text-lg font-semibold text-ink">Local data</h2>
                <p className="mt-1 text-sm leading-relaxed text-ink-muted">
                  Domain records displayed elsewhere are browser-local data and are not connected to your backend account.
                  Local data controls are unavailable while integration is in progress.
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
