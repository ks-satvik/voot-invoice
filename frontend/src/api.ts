export type User = { id: string; organization_id: string; email: string; full_name: string; role: string }
export type Extraction = { vendor_name?: string; invoice_number?: string; invoice_date?: string; due_date?: string; currency?: string; subtotal?: string; tax?: string; total?: string; provider: string; confidence?: string }
export type Document = { id: string; original_filename: string; content_type: string; byte_size: number; status: string; created_at: string; updated_at: string; failure_reason?: string; extraction?: Extraction }

let csrf = document.cookie.match(/(?:^|; )voot_csrf=([^;]*)/)?.[1] ?? ''

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  if (!['GET', 'HEAD'].includes(init.method ?? 'GET')) headers.set('X-CSRF-Token', decodeURIComponent(csrf))
  const response = await fetch(`/api/v1${path}`, { ...init, headers, credentials: 'include' })
  const body = response.status === 204 ? undefined : await response.json().catch(() => undefined)
  if (!response.ok) throw new Error(body?.detail ?? body?.error?.message ?? 'Request failed')
  return body as T
}

export const api = {
  me: () => request<User>('/auth/me'),
  login: async (email: string, password: string) => {
    const result = await request<{user: User; csrf_token: string}>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) })
    csrf = result.csrf_token
    return result.user
  },
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  dashboard: () => request<{total: number; needs_review: number; approved: number; failed: number}>('/documents/dashboard'),
  documents: (search = '', status = '') => request<{items: Document[]; total: number}>(`/documents?search=${encodeURIComponent(search)}&${status ? `status=${status}` : ''}`),
  document: (id: string) => request<Document>(`/documents/${id}`),
  upload: (files: File[]) => { const form = new FormData(); files.forEach(file => form.append('files', file)); return request<Document[]>('/documents', { method: 'POST', body: form }) },
  saveExtraction: (id: string, data: Partial<Extraction>) => request<Document>(`/documents/${id}/extraction`, { method: 'PUT', body: JSON.stringify(data) }),
  review: (id: string, decision: 'APPROVED' | 'REJECTED', reason?: string) => request<Document>(`/documents/${id}/review`, { method: 'POST', body: JSON.stringify({ decision, reason }) }),
  comment: (id: string, body: string) => request(`/documents/${id}/comments`, { method: 'POST', body: JSON.stringify({ body }) }),
  audit: (id: string) => request<Array<{id: string; event_type: string; created_at: string; details: object}>>(`/documents/${id}/audit`),
}

