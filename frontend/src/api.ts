import type {
  Account,
  AccountType,
  ChatReply,
  ChatSession,
  ChatSessionDetail,
  Customer,
  DisputeJob,
  JobStatus,
  Stats,
  Transaction,
} from './types'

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

export interface Result<T> {
  data: T
  status: number
}

async function request<T>(method: string, path: string, body?: unknown): Promise<Result<T>> {
  let res: Response
  try {
    res = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'Could not reach the API. Is it running on port 8000?')
  }
  const isJson = res.headers.get('content-type')?.includes('application/json')
  const data: unknown = isJson ? await res.json() : await res.text()
  if (!res.ok) throw new ApiError(res.status, errorMessage(data))
  return { data: data as T, status: res.status }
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
  health: () => request<{ status: string }>('GET', '/health'),
  customers: () => request<Customer[]>('GET', '/customers'),
  createCustomer: (name: string) => request<Customer>('POST', '/customers', { name }),
  openAccount: (customerId: string, type: AccountType, openingBalance: string) =>
    request<Account>('POST', `${customerPath(customerId)}/accounts`, {
      type,
      opening_balance: openingBalance,
    }),
  postTransaction: (customerId: string, accountId: string, merchant: string, amount: string) =>
    request<Transaction>('POST', `${customerPath(customerId)}/transactions`, {
      account_id: accountId,
      merchant,
      amount,
    }),
  transactions: (customerId: string) =>
    request<Transaction[]>('GET', `${customerPath(customerId)}/transactions?limit=50`),
  chat: (customerId: string, sessionId: string, message: string) =>
    request<ChatReply>('POST', '/assistant/chat', {
      customer_id: customerId,
      session_id: sessionId,
      message,
    }),
  chatSessions: (customerId: string, offset = 0) => {
    const query = new URLSearchParams({ customer_id: customerId, offset: String(offset) })
    return request<ChatSession[]>('GET', `/assistant/sessions?${query}`)
  },
  chatSession: (customerId: string, sessionId: string, before?: number) => {
    const query = new URLSearchParams({ customer_id: customerId })
    if (before !== undefined) query.set('before', String(before))
    return request<ChatSessionDetail>(
      'GET', `/assistant/sessions/${encodeURIComponent(sessionId)}?${query}`,
    )
  },
  submitDispute: (body: {
    customer_id: string
    transaction_id: string
    amount: string
    dispute_reason: string
  }) => request<DisputeJob>('POST', '/disputes', body),
  disputes: (customerId: string, status?: JobStatus) => {
    const query = new URLSearchParams({ customer_id: customerId })
    if (status) query.set('status', status)
    return request<DisputeJob[]>('GET', `/disputes?${query}`)
  },
  dispute: (jobId: string) => request<DisputeJob>('GET', jobPath(jobId)),
  retryDispute: (jobId: string) => request<DisputeJob>('POST', `${jobPath(jobId)}/retry`),
  stats: () => request<Stats>('GET', '/stats'),
}
