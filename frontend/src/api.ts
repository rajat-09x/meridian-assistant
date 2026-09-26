import type {
  Account,
  AccountType,
  ChatReply,
  Customer,
  DisputeJob,
  Stats,
  Transaction,
} from './types'

export interface ApiCall {
  id: number
  method: string
  path: string
  status: number | null
  ms: number
  request?: unknown
  response?: unknown
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : 'Something went wrong'
}

let calls: ApiCall[] = []
let nextId = 1
const listeners = new Set<() => void>()

// A tiny store behind the "API calls" panel.
export const apiLog = {
  subscribe(listener: () => void) {
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  },
  snapshot: () => calls,
  clear() {
    calls = []
    listeners.forEach((listener) => listener())
  },
}

function record(call: Omit<ApiCall, 'id'>) {
  calls = [{ ...call, id: nextId++ }, ...calls].slice(0, 25)
  listeners.forEach((listener) => listener())
}

interface Options {
  body?: unknown
  quiet?: boolean // background refreshes stay out of the API log
}

export interface Result<T> {
  data: T
  status: number
}

async function request<T>(
  method: string,
  path: string,
  { body, quiet = false }: Options = {},
): Promise<Result<T>> {
  const started = performance.now()
  let status: number | null = null
  let data: unknown
  try {
    const res = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    status = res.status
    const isJson = res.headers.get('content-type')?.includes('application/json')
    data = isJson ? await res.json() : await res.text()
    if (!res.ok) throw new ApiError(res.status, errorMessage(data))
    return { data: data as T, status: res.status }
  } catch (err) {
    if (err instanceof ApiError) throw err
    throw new ApiError(0, 'Could not reach the API. Is it running on port 8000?')
  } finally {
    if (!quiet) {
      const ms = Math.round(performance.now() - started)
      record({ method, path, status, ms, request: body, response: data })
    }
  }
}

// FastAPI errors look like {"detail": "..."} or {"detail": [{"loc": [...], "msg": "..."}]}.
function errorMessage(data: unknown): string {
  if (data && typeof data === 'object' && 'detail' in data) {
    const { detail } = data as { detail: unknown }
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail) && detail.length > 0) {
      const { loc, msg } = detail[0] as { loc?: (string | number)[]; msg?: string }
      const field = loc?.filter((part) => part !== 'body').join('.')
      return field ? `${field}: ${msg}` : (msg ?? 'Invalid input')
    }
  }
  return 'Request failed'
}

const customerPath = (id: string) => `/customers/${encodeURIComponent(id)}`
const jobPath = (id: string) => `/disputes/${encodeURIComponent(id)}`

export const api = {
  health: () => request<{ status: string }>('GET', '/health', { quiet: true }),
  customers: () => request<Customer[]>('GET', '/customers', { quiet: true }),
  createCustomer: (name: string) => request<Customer>('POST', '/customers', { body: { name } }),
  openAccount: (customerId: string, type: AccountType, openingBalance: string) =>
    request<Account>('POST', `${customerPath(customerId)}/accounts`, {
      body: { type, opening_balance: openingBalance },
    }),
  postTransaction: (customerId: string, accountId: string, merchant: string, amount: string) =>
    request<Transaction>('POST', `${customerPath(customerId)}/transactions`, {
      body: { account_id: accountId, merchant, amount },
    }),
  transactions: (customerId: string) =>
    request<Transaction[]>('GET', `${customerPath(customerId)}/transactions?limit=50`, {
      quiet: true,
    }),
  chat: (customerId: string, sessionId: string, message: string) =>
    request<ChatReply>('POST', '/assistant/chat', {
      body: { customer_id: customerId, session_id: sessionId, message },
    }),
  submitDispute: (body: {
    customer_id: string
    transaction_id: string
    amount: string
    dispute_reason: string
  }) => request<DisputeJob>('POST', '/disputes', { body }),
  disputes: (customerId: string) =>
    request<DisputeJob[]>('GET', `/disputes?customer_id=${encodeURIComponent(customerId)}`, {
      quiet: true,
    }),
  dispute: (jobId: string) => request<DisputeJob>('GET', jobPath(jobId)),
  retryDispute: (jobId: string) => request<DisputeJob>('POST', `${jobPath(jobId)}/retry`),
  stats: () => request<Stats>('GET', '/stats', { quiet: true }),
}
