import { fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import { App } from './App'

function renderApp(path = '/') {
  return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><MemoryRouter initialEntries={[path]}><App/></MemoryRouter></QueryClientProvider>)
}

test('unauthenticated visitor sees the login workflow', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'Authentication required' }), { status: 401, headers: { 'Content-Type': 'application/json' } })))
  renderApp()
  expect(await screen.findByRole('heading', { name: /welcome back/i })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /sign in securely/i })).toBeEnabled()
  fireEvent.click(screen.getByRole('button', { name: /create your credentials/i }))
  expect(screen.getByRole('heading', { name: /request workspace access/i })).toBeInTheDocument()
  expect(screen.getByLabelText(/workspace id/i)).toBeRequired()
  expect(screen.getByRole('button', { name: /submit access request/i })).toBeEnabled()
})

test('authenticated dashboard renders database-backed intelligence signals', async () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    const body = url.endsWith('/auth/me')
      ? { id: 'user-1', organization_id: 'org-1', email: 'admin@example.com', full_name: 'Admin User', role: 'ADMIN' }
      : { total: 8, needs_review: 3, approved: 4, rejected: 1, failed: 0, validation_issues: 2, duplicate_warnings: 1, totals_by_currency: { USD: '1296.00' }, trends: [], recent_activity: [], recent_decisions: [], review_workload: [] }
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
  renderApp('/')
  expect(await screen.findByText(/validation exceptions/)).toHaveTextContent('2 validation exceptions')
  expect(screen.getByText(/duplicate warnings/)).toHaveTextContent('1 duplicate warnings')
  expect(screen.getByText('1296.00')).toBeInTheDocument()
})

