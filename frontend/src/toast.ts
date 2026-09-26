export type Tone = 'success' | 'info' | 'error'

export interface Toast {
  id: number
  tone: Tone
  title: string
  text?: string
}

let toasts: Toast[] = []
let nextId = 1
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((listener) => listener())

export const toastStore = {
  subscribe(listener: () => void) {
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  },
  snapshot: () => toasts,
}

export function dismiss(id: number) {
  toasts = toasts.filter((t) => t.id !== id)
  emit()
}

export function notify(tone: Tone, title: string, text?: string) {
  const id = nextId++
  toasts = [...toasts, { id, tone, title, text }].slice(-4)
  emit()
  window.setTimeout(() => dismiss(id), tone === 'error' ? 7000 : 4500)
}
