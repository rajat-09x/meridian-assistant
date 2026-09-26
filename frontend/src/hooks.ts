import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { apiLog } from './api'
import { toastStore } from './toast'

/** Calls `fn` right away, then every `ms`, while `enabled`. */
export function usePolling(fn: () => void, ms: number, enabled = true) {
  const latest = useRef(fn)
  useEffect(() => {
    latest.current = fn
  })
  useEffect(() => {
    if (!enabled) return
    latest.current()
    const id = window.setInterval(() => latest.current(), ms)
    return () => window.clearInterval(id)
  }, [ms, enabled])
}

export function useApiLog() {
  return useSyncExternalStore(apiLog.subscribe, apiLog.snapshot)
}

export function useToasts() {
  return useSyncExternalStore(toastStore.subscribe, toastStore.snapshot)
}

/** useState that survives a reload. Storage can be blocked, so failures fall back to memory. */
export function useStoredState<T extends string>(key: string, initial: () => T) {
  const [value, setValue] = useState<T>(() => {
    try {
      return (localStorage.getItem(key) as T | null) ?? initial()
    } catch {
      return initial()
    }
  })
  useEffect(() => {
    try {
      localStorage.setItem(key, value)
    } catch {
      // not persisted, which is fine
    }
  }, [key, value])
  return [value, setValue] as const
}
