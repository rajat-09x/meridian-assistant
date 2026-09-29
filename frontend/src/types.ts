export type Intent =
  | 'BALANCE_INQUIRY'
  | 'DISPUTE_INITIATION'
  | 'FEE_INQUIRY'
  | 'GENERAL_FAQ'
  | 'ESCALATE_HUMAN'

export type AccountType = 'checking' | 'savings'
export type JobStatus = 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED'
export type RiskLevel = 'LOW' | 'MEDIUM' | 'HIGH'

export interface Account {
  account_id: string
  type: AccountType
  balance: string
  created_at: string
}

export interface Customer {
  customer_id: string
  name: string
  created_at: string
  accounts: Account[]
}

export interface Transaction {
  transaction_id: string
  account_id: string
  merchant: string
  amount: string
  created_at: string
}

export interface ChatReply {
  session_id: string
  intent: Intent
  confidence_score: number
  suggested_action: string
  tools_used: string[]
  fallback: boolean
}

export interface ChatSession {
  customer_id: string
  session_id: string
  title: string
  created_at: string
  updated_at: string
  turn_count: number
}

export interface ChatTurn {
  turn_id: number
  message: string
  reply: ChatReply | null
  status: 'PENDING' | 'COMPLETED' | 'INTERRUPTED'
  created_at: string
  finished_at: string | null
}

export interface ChatSessionDetail {
  session: ChatSession
  turns: ChatTurn[]
  has_more: boolean
}

export interface Enrichment {
  risk_level: RiskLevel
  dispute_category: 'UNAUTHORIZED_CHARGE' | 'BILLING_ERROR' | 'MERCHANT_DISPUTE' | 'OTHER'
  summary: string
}

export interface DisputeJob {
  job_id: string
  customer_id: string
  transaction_id: string
  amount: string
  dispute_reason: string
  status: JobStatus
  attempts: number
  last_error: string | null
  enrichment: Enrichment | null
  created_at: string
  updated_at: string
  started_at: string | null
  finished_at: string | null
}

export interface Stats {
  queue_depth: number
  jobs_by_status: Record<JobStatus, number>
  avg_processing_seconds: number | null
}
