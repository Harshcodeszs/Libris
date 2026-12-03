import { apiRequest } from './apiClient.js'
import { ROLE } from './constants.js'
import { normalizePhone } from './validation.js'

const roles = {
  Student: ROLE.STUDENT,
  Librarian: ROLE.LIBRARIAN,
  Superlibrarian: ROLE.SUPER,
}

export function login(email, password) {
  return apiRequest('/auth/login', { method: 'POST', body: { email, password } })
}

export async function loadUser() {
  const identity = await apiRequest('/auth/me')
  const role = roles[identity.role]
  if (!role) throw new Error('Unsupported account role')
  const profile = await apiRequest(identity.role === 'Student' ? '/students/me' : '/librarians/me')
  return {
    id: identity.profile_id,
    accountId: identity.account_id,
    role,
    firstName: profile.first_name,
    lastName: profile.last_name,
    name: `${profile.first_name} ${profile.last_name}`,
    email: identity.email,
    contactNumber: profile.contact_number || '',
    maxLoan: profile.max_loan || 5,
    createdAt: profile.created_at,
    activeCount: profile.active_count,
    unpaidTotal: profile.unpaid_total,
    processedLoanCount: profile.processed_loan_count,
    mustChangePassword: identity.must_change_password,
    isVerified: identity.role === 'Student' ? profile.email_verified : true,
  }
}

export function logout() {
  return apiRequest('/auth/logout', { method: 'POST' })
}

export function changePassword(currentPassword, newPassword) {
  return apiRequest('/auth/change-password', {
    method: 'POST', body: { current_password: currentPassword, new_password: newPassword },
  })
}

export function enrollMfa() {
  return apiRequest('/auth/mfa/enroll', { method: 'POST' })
}

export function confirmMfa(code) {
  return apiRequest('/auth/mfa/confirm', { method: 'POST', body: { code } })
}

export function verifyMfa(code) {
  return apiRequest('/auth/mfa/verify', { method: 'POST', body: { code } })
}

export function register(values) {
  return apiRequest('/auth/register', {
    method: 'POST',
    body: {
      first_name: values.firstName,
      last_name: values.lastName,
      email: values.email,
      contact_number: normalizePhone(values.contactNumber),
      password: values.password,
    },
  })
}

export function resendVerification(email) {
  return apiRequest('/auth/resend-verification', { method: 'POST', body: { email } })
}

export function verifyEmail(token) {
  return apiRequest('/auth/verify-email', { method: 'POST', body: { token } })
}

export function forgotPassword(email) {
  return apiRequest('/auth/forgot-password', { method: 'POST', body: { email } })
}

export function resetPassword(token, newPassword) {
  return apiRequest('/auth/reset-password', {
    method: 'POST', body: { token, new_password: newPassword },
  })
}
