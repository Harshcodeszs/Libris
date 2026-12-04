import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef } from 'react'
import * as authApi from '../lib/authRequests'
import { authDestination, authReducer, initialAuth, mayEnterStep, requireNextStep, shouldRefreshOnFocus } from './authState'
import { ROLE } from '../lib/constants'

export const ROLE_HOME = {
  [ROLE.STUDENT]: '/student',
  [ROLE.LIBRARIAN]: '/librarian',
  [ROLE.SUPER]: '/super',
}

export const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [state, dispatch] = useReducer(authReducer, initialAuth)
  const generation = useRef(0)
  const statusRef = useRef(state.status)
  statusRef.current = state.status

  const refresh = useCallback(async () => {
    const request = ++generation.current
    dispatch({ type: 'loading' })
    try {
      const user = await authApi.loadUser()
      if (generation.current === request) dispatch({ type: 'full', user })
      return user
    } catch (error) {
      if (generation.current === request) {
        dispatch({ type: error.status === 401 || error.status === 403 ? 'anonymous' : 'unavailable' })
      }
      return null
    }
  }, [])

  // Keep the current screen mounted while reconciling a successful profile write.
  const refreshProfile = useCallback(async () => {
    const request = ++generation.current
    try {
      const user = await authApi.loadUser()
      if (generation.current === request) dispatch({ type: 'full', user })
      return user
    } catch (error) {
      if (generation.current === request && (error.status === 401 || error.status === 403)) {
        dispatch({ type: 'anonymous' })
      }
      throw error
    }
  }, [])

  useEffect(() => {
    refresh()
    const onFocus = () => {
      if (shouldRefreshOnFocus(statusRef.current)) refresh()
    }
    window.addEventListener('focus', onFocus)
    return () => {
      generation.current += 1
      window.removeEventListener('focus', onFocus)
    }
  }, [refresh])

  const advance = useCallback(async (step) => {
    const request = ++generation.current
    try {
      requireNextStep(step)
    } catch (error) {
      dispatch({ type: 'anonymous' })
      throw error
    }
    if (step === 'full') {
      dispatch({ type: 'loading' })
      try {
        const user = await authApi.loadUser()
        if (generation.current === request) dispatch({ type: 'full', user })
        return user
      } catch (error) {
        if (generation.current === request) {
          dispatch({ type: error.status === 401 || error.status === 403 ? 'anonymous' : 'unavailable' })
        }
        throw error
      }
    }
    dispatch({ type: 'restricted', step })
    return null
  }, [])

  const signIn = useCallback(async (email, password) => {
    const { next_step: step } = await authApi.login(email, password)
    await advance(step)
    return step
  }, [advance])

  const signOut = useCallback(async () => {
    try {
      await authApi.logout()
    } catch (error) {
      if (error.status !== 401) throw error
    }
    generation.current += 1
    dispatch({ type: 'anonymous' })
  }, [])

  const user = state.user
  const value = useMemo(
    () => ({
      user,
      status: state.status,
      nextStep: state.nextStep,
      destination: authDestination(state),
      mayEnterStep: (step) => mayEnterStep(state, step),
      advance,
      signIn,
      signOut,
      refresh,
      refreshProfile,
      isAuthenticated: state.status === 'full',
      home: user ? ROLE_HOME[user.role] : '/login',
    }),
    [state, user, advance, signIn, signOut, refresh, refreshProfile],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside <AuthProvider>')
  return context
}
