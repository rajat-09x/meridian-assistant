import { CircleAlert, CircleCheck, Info, X } from 'lucide-react'
import { useToasts } from '../hooks'
import { dismiss } from '../toast'

const ICONS = { success: CircleCheck, info: Info, error: CircleAlert }

export function Toaster() {
  const toasts = useToasts()
  return (
    <div className="toaster" role="status" aria-live="polite">
      {toasts.map((toast) => {
        const Icon = ICONS[toast.tone]
        return (
          <div key={toast.id} className={`toast toast-${toast.tone}`}>
            <span className="toast-icon">
              <Icon size={18} aria-hidden />
            </span>
            <div className="toast-body">
              <strong>{toast.title}</strong>
              {toast.text && <span>{toast.text}</span>}
            </div>
            <button
              type="button"
              className="icon-btn icon-btn-sm"
              aria-label="Dismiss"
              onClick={() => dismiss(toast.id)}
            >
              <X size={15} aria-hidden />
            </button>
          </div>
        )
      })}
    </div>
  )
}
