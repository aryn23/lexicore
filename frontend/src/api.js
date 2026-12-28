import axios from 'axios'

// The access token lives in memory only. The refresh token is an httpOnly cookie that scripts cannot read.
let token = null
let refreshing = null
let onSignOut = () => {}

export const http = axios.create({ baseURL: '/api' })
export const setToken = (t) => { token = t }
export const setSignOut = (fn) => { onSignOut = fn }

http.interceptors.request.use((c) => {
  if (token) c.headers.Authorization = `Bearer ${token}`
  return c
})

export function refresh() {
  refreshing ??= axios.post('/api/auth/refresh').then((r) => { token = r.data.access_token; return r.data }).finally(() => { refreshing = null })
  return refreshing
}

http.interceptors.response.use((r) => r, async (e) => {
  const c = e.config
  if (e.response?.status === 401 && c && !c.retried && !c.url.startsWith('/auth/login')) {
    c.retried = true
    try { await refresh() } catch { onSignOut(); throw e }
    return http(c)
  }
  throw e
})

export async function message(e) {
  let d = e?.response?.data
  if (d instanceof Blob) { try { d = JSON.parse(await d.text()) } catch { d = null } }
  if (typeof d?.detail === 'string') return d.detail
  if (Array.isArray(d?.detail)) return d.detail.map((x) => `${String(x.loc?.at(-1) ?? '').replaceAll('_', ' ')}: ${x.msg}`).join('. ')
  if (e?.response) return `The server could not complete this (error ${e.response.status}). Try again.`
  return 'The server cannot be reached. Check that the backend is running.'
}

export const get = (u, params) => http.get(u, { params }).then((r) => r.data)
export const post = (u, b) => http.post(u, b).then((r) => r.data)
export const put = (u, b) => http.put(u, b).then((r) => r.data)
export const patch = (u, b) => http.patch(u, b).then((r) => r.data)
export const del = (u) => http.delete(u)

export async function download(u, params) {
  const r = await http.get(u, { params, responseType: 'blob' })
  const name = decodeURIComponent(/filename\*=UTF-8''(.+)$/.exec(r.headers['content-disposition'] || '')?.[1] || 'download')
  const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(r.data), download: name })
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 5000)
}
