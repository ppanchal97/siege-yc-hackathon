import { useCallback, useState } from 'react'

export function useSiegeRun() {
  const [isStarting, setIsStarting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const startRun = useCallback(async (targetUrl: string) => {
    setIsStarting(true)
    setError(null)
    try {
      const res = await fetch('/api/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_url: targetUrl }),
      })
      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        const msg = data.detail || `Server error (${res.status})`
        setError(msg)
        return null
      }
      const data = await res.json()
      return data.run_id as string
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Network error')
      return null
    } finally {
      setIsStarting(false)
    }
  }, [])

  return { startRun, isStarting, error }
}
