export type User = { id: string; organization_id: string; email: string; full_name: string; role: string }
export type Extraction = { vendor_name?: string; invoice_number?: string; invoice_date?: string; due_date?: string; currency?: string; subtotal?: string; tax?: string; total?: string; provider: string; confidence?: string; document_type?: string; provider_model_id?: string; classification_confidence?: string; review_priority: number; review_reasons: string[]; evidence: Record<string, unknown>; human_corrected_fields?: string[]; line_items?: Array<{id:string;description:string;quantity?:string;unit_price?:string;tax?:string;amount:string}> }
export type Document = { id: string; original_filename: string; content_type: string; byte_size: number; status: string; created_at: string; updated_at: string; failure_reason?: string; vendor_id?: string; exception_count:number; duplicate_count:number; extraction?: Extraction }
export type Finding = { id: string; rule_code: string; severity: 'INFO'|'WARNING'|'ERROR'; field_name?: string; message: string; expected_value?: string; actual_value?: string; requires_review: boolean }
export type Duplicate = { id: string; matched_document_id: string; match_type: string; reason: string; score?: string }
export type GLSuggestion = { account_id: string; account_code: string; account_name: string; reason: string; supporting_document_fields: string[]; provider: string; recommendation_rank: number }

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
  requestWorkspaceAccess: (data:{workspace_id:string;full_name:string;email:string;password:string}) => request<{message:string}>('/auth/join-requests',{method:'POST',body:JSON.stringify(data)}),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  dashboard: (range = '') => request<{total: number; needs_review: number; approved: number; rejected: number; failed: number; validation_issues: number; duplicate_warnings: number; totals_by_currency: Record<string,string>; trends:Array<Record<string,string|number>>; recent_activity:Array<Record<string,string>>; recent_decisions:Array<Record<string,string>>; review_workload:Array<Record<string,string|number>>}>(`/documents/dashboard${range}`),
  documents: (params: Record<string,string|number|boolean> = {}) => request<{items: Document[]; total: number; page:number;page_size:number}>(`/documents?${new URLSearchParams(Object.entries(params).filter(([,v])=>v!==''&&v!==undefined).map(([k,v])=>[k,String(v)])).toString()}`),
  document: (id: string) => request<Document>(`/documents/${id}`),
  upload: (files: File[]) => { const form = new FormData(); files.forEach(file => form.append('files', file)); return request<Document[]>('/documents', { method: 'POST', body: form }) },
  saveExtraction: (id: string, data: Partial<Extraction>) => request<Document>(`/documents/${id}/extraction`, { method: 'PUT', body: JSON.stringify(data) }),
  review: (id: string, decision: 'APPROVED' | 'REJECTED', reason?: string) => request<Document>(`/documents/${id}/review`, { method: 'POST', body: JSON.stringify({ decision, reason }) }),
  comment: (id: string, body: string) => request(`/documents/${id}/comments`, { method: 'POST', body: JSON.stringify({ body }) }),
  audit: (id: string) => request<Array<{id: string; event_type: string; created_at: string; details: object}>>(`/documents/${id}/audit`),
  findings: (id: string) => request<Finding[]>(`/documents/${id}/validation-issues`),
  duplicates: (id: string) => request<Duplicate[]>(`/documents/${id}/duplicates`),
  glSuggestions: (id: string) => request<GLSuggestion[]>(`/documents/${id}/gl-suggestions`),
  generateGL: (id: string) => request<GLSuggestion[]>(`/documents/${id}/gl-suggestions`, { method: 'POST' }),
  reprocess: (id: string) => request(`/documents/${id}/reprocess`, { method: 'POST' }),
  draftEmail: (id: string, issueIds: string[]) => request<{id:string;subject:string;body:string;referenced_issue_ids:string[];provider:string}>(`/documents/${id}/email-drafts`, { method: 'POST', body: JSON.stringify({ issue_ids: issueIds }) }),
  comments: (id:string) => request<Array<{id:string;body:string;author:string;created_at:string}>>(`/documents/${id}/comments`),
  vendors: (search='') => request<Array<Record<string,unknown>>>(`/vendors?search=${encodeURIComponent(search)}`),
  createVendor: (data:Record<string,unknown>) => request('/vendors',{method:'POST',body:JSON.stringify(data)}),
  glAccounts: () => request<Array<Record<string,unknown>>>('/gl-accounts'),
  createGL: (data:Record<string,unknown>) => request('/gl-accounts',{method:'POST',body:JSON.stringify(data)}),
  reviewQueue: () => request<Array<Record<string,unknown>>>('/reviews'),
  exceptions: () => request<Array<Record<string,unknown>>>('/exceptions'),
  resolveException: (id:string) => request(`/exceptions/${id}/resolve`,{method:'POST',body:JSON.stringify({status:'RESOLVED'})}),
  disposeDuplicate: (id:string, disposition:'DUPLICATE'|'NOT_DUPLICATE') => request(`/duplicates/${id}/disposition`,{method:'POST',body:JSON.stringify({disposition})}),
  analytics: (range='') => request<Record<string,unknown>>(`/analytics${range}`),
  auditEvents: () => request<Array<Record<string,unknown>>>('/audit-events'),
  processingJobs: () => request<Array<Record<string,unknown>>>('/processing-jobs'),
  retryJob: (id:string) => request(`/processing-jobs/${id}/retry`,{method:'POST'}),
  team: () => request<Array<Record<string,unknown>>>('/team'),
  teamJoinRequests: (search='') => request<Array<Record<string,unknown>>>(`/team/join-requests?search=${encodeURIComponent(search)}`),
  approveTeamJoinRequest: (id:string,role:'ADMIN'|'REVIEWER') => request(`/team/join-requests/${id}/approve`,{method:'POST',body:JSON.stringify({role})}),
  updateRole: (id:string,role:string) => request(`/team/${id}/role`,{method:'PATCH',body:JSON.stringify({role})}),
  settings: () => request<Record<string,unknown>>('/workspace-settings'),
}

