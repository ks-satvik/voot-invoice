import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import { App } from './App'

vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'Authentication required' }), { status: 401, headers: { 'Content-Type': 'application/json' } })))

test('unauthenticated visitor sees the login workflow', async () => {
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><MemoryRouter><App/></MemoryRouter></QueryClientProvider>)
  expect(await screen.findByRole('heading', { name: /welcome back/i })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /sign in securely/i })).toBeEnabled()
})

