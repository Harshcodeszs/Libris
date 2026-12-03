import { useEffect, useState } from 'react'
import { AlertCircle, KeyRound, LogOut, ShieldCheck } from 'lucide-react'
import { QRCodeSVG } from 'qrcode.react'
import { useAuth } from '../../context/AuthContext'
import { confirmMfa, enrollMfa, verifyMfa } from '../../lib/authRequests'
import Brand from '../../components/layout/Brand'
import Button from '../../components/ui/Button'
import Input from '../../components/ui/Input'

export function setupKeyFromUri(uri) {
  try {
    const url = new URL(uri)
    return url.protocol === 'otpauth:' && url.hostname === 'totp'
      ? url.searchParams.get('secret') || ''
      : ''
  } catch {
    return ''
  }
}

export function EnrollmentCode({ uri }) {
  const key = setupKeyFromUri(uri)
  if (!key) return null
  return (
    <div className="space-y-4 rounded-xl border border-cream-200 bg-cream-50 p-4 text-center">
      <p className="text-sm text-ink-muted">Scan this code with your authenticator app.</p>
      <div className="mx-auto w-fit rounded-xl bg-white p-3">
        <QRCodeSVG value={uri} size={176} title="Authenticator setup code" />
      </div>
      <p className="text-xs text-ink-muted">Can’t scan it? Enter this setup key manually:</p>
      <code className="block break-all rounded-lg bg-white p-2 text-sm font-semibold tracking-wider text-ink">{key}</code>
      <p className="text-xs text-ink-faint">Keep this key private. It is shown only while you set up this authenticator.</p>
    </div>
  )
}

export default function StaffMfa() {
  const { nextStep, advance, signOut } = useAuth()
  const enrolling = nextStep === 'mfa_enroll'
  const [uri, setUri] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (!enrolling) return undefined
    let active = true
    enrollMfa()
      .then(({ otpauth_uri: value }) => {
        if (!setupKeyFromUri(value)) throw new Error('Authenticator setup is unavailable. Please sign in again.')
        if (active) setUri(value)
      })
      .catch(() => {
        if (active) setError('Could not load authenticator setup. Sign in again to retry.')
      })
    return () => { active = false }
  }, [enrolling])

  async function submit(event) {
    event.preventDefault()
    if (submitting || !/^\d{6}$/.test(code) || (enrolling && !uri)) return
    setError('')
    setSubmitting(true)
    try {
      const result = enrolling ? await confirmMfa(code) : await verifyMfa(code)
      setCode('')
      await advance(result.next_step)
    } catch (failure) {
      setCode('')
      setError(failure.status === 401
        ? 'Invalid code or expired session. Check your code; sign in again if needed.'
        : failure.message)
    } finally {
      setSubmitting(false)
    }
  }

  async function leave() {
    setError('')
    try {
      await signOut()
    } catch {
      setError('Could not sign out. Check your connection and try again.')
    }
  }

  return (
    <div className="min-h-screen bg-cream-100 paper-grain">
      <header className="border-b border-cream-300 bg-cream-100/80 backdrop-blur">
        <div className="container-page flex h-16 items-center justify-between">
          <Brand />
          <Button variant="ghost" size="sm" onClick={leave}><LogOut size={15} />Sign out</Button>
        </div>
      </header>
      <main className="container-page py-10 sm:py-16">
        <div className="mx-auto max-w-lg animate-slide-up">
          <div className="card overflow-hidden">
            <div className="border-b border-cream-200 bg-cream-50 px-6 py-7 sm:px-8">
              <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-forest-800 text-cream-50 shadow-sm">
                <ShieldCheck size={20} aria-hidden="true" />
              </span>
              <h1 className="mt-4 font-display text-3xl font-semibold tracking-tight text-ink">
                {enrolling ? 'Set up authenticator' : 'Verify your sign-in'}
              </h1>
              <p className="mt-2 text-sm leading-relaxed text-ink-muted">
                {enrolling
                  ? 'Add Libris to your authenticator app, then enter its six-digit code to finish setup.'
                  : 'Enter the current six-digit code from your authenticator app.'}
              </p>
            </div>
            <div className="space-y-5 px-6 py-6 sm:px-8">
              {error && <p role="alert" className="flex gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700"><AlertCircle size={16} />{error}</p>}
              {enrolling && (uri ? <EnrollmentCode uri={uri} /> : !error && <p role="status" className="text-sm text-ink-muted">Loading authenticator setup…</p>)}
              <form onSubmit={submit} className="space-y-4">
                <Input
                  label="Authenticator code"
                  icon={KeyRound}
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={code}
                  onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))}
                  required
                />
                <Button type="submit" size="lg" className="w-full" loading={submitting} disabled={code.length !== 6 || (enrolling && !uri)}>
                  {enrolling ? 'Confirm setup' : 'Verify code'}
                </Button>
              </form>
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}
