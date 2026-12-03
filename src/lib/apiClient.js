// Browser requests use the same-origin /api gateway; cookies are browser-managed.
export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function csrfCookie() {
  if (typeof document === 'undefined') return null
  const entry = document.cookie.split(';').map((part) => part.trim())
    .find((part) => part.startsWith('lblms_csrf='))
  if (!entry) return null
  try {
    return decodeURIComponent(entry.slice('lblms_csrf='.length))
  } catch {
    return null
  }
}

export async function apiRequest(path, { method = 'GET', body, query, signal } = {}) {
  if (typeof path !== 'string' || !/^\/[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_-]+)*\/?$/.test(path)
    || path === '/api' || path.startsWith('/api/')) {
    throw new TypeError('API path must start with a safe relative route')
  }

  const suffix = query
    ? new URLSearchParams(Object.entries(query).filter(([, value]) => value !== null && value !== undefined))
    : null
  const url = `/api${path}${suffix?.size ? `?${suffix}` : ''}`
  const verb = method.toUpperCase()
  const headers = new Headers()
  if (body !== undefined) headers.set('content-type', 'application/json')
  if (!['GET', 'HEAD', 'OPTIONS'].includes(verb)) {
    const token = csrfCookie()
    if (token) headers.set('x-csrf-token', token)
  }

  let result
  try {
    result = await fetch(url, {
      method: verb,
      credentials: 'same-origin',
      headers,
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
      ...(signal ? { signal } : {}),
    })
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    throw new ApiError('Network request failed', 0)
  }

  if (result.status === 204) return null
  const payload = result.headers.get('content-type')?.includes('application/json')
    ? await result.json().catch(() => null)
    : null
  if (!result.ok) {
    const message = typeof payload?.detail === 'string' ? payload.detail : 'Invalid request'
    throw new ApiError(message, result.status)
  }
  return payload
}
