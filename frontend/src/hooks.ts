import { useEffect, useRef } from 'react'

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
