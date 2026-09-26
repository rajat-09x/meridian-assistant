import { useEffect, useRef, useSyncExternalStore } from 'react'
import { apiLog } from './api'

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
