export const initialAuth = { status: 'loading', user: null, nextStep: null }

export function requireNextStep(step) {
  if (!['full', 'password_change', 'mfa_enroll', 'mfa_pending'].includes(step)) {
    throw new Error('Unsupported sign-in step')
  }
  return step
}

export function authReducer(state, action) {
  switch (action.type) {
    case 'loading':
      return initialAuth
    case 'anonymous':
    case 'unavailable':
      return { status: action.type, user: null, nextStep: null }
    case 'restricted':
      if (requireNextStep(action.step) === 'full') throw new Error('Unsupported sign-in step')
      return { status: 'restricted', user: null, nextStep: action.step }
    case 'full':
      if (!action.user) throw new Error('Full session requires a profile')
      return { status: 'full', user: action.user, nextStep: null }
    default:
      return state
  }
}

export function authDestination(state) {
  if (state.status === 'restricted') {
    return state.nextStep === 'password_change' ? '/change-password' : '/staff/mfa'
  }
  if (state.status !== 'full') return null
  return { student: '/student', librarian: '/librarian', superlibrarian: '/super' }[state.user.role] || null
}

export function mayEnterStep(state, step) {
  if (step === 'password_change') {
    return state.status === 'full' || (state.status === 'restricted' && state.nextStep === 'password_change')
  }
  if (step === 'mfa') {
    return state.status === 'restricted' && ['mfa_enroll', 'mfa_pending'].includes(state.nextStep)
  }
  return false
}

export function shouldRefreshOnFocus(status) {
  return status !== 'restricted' && status !== 'loading'
}
