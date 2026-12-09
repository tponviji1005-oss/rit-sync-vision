import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../services/api'

export type ApiState<T> = {
  data: T | null
  error: ApiError | null
  loading: boolean
  reload: () => void
}

type Result<T> = { key: string; data: T | null; error: ApiError | null }

function toApiError(err: unknown): ApiError {
  return err instanceof ApiError ? err : new ApiError(String(err), 0)
}

/**
 * Load data when `deps` change or on reload(). The last data stays visible while reloading;
 * `loading` is true until the request for the current deps has settled.
 */
export function useApi<T>(load: () => Promise<T>, deps: unknown[] = []): ApiState<T> {
  const [tick, setTick] = useState(0)
  const key = `${JSON.stringify(deps)}#${tick}`
  const [result, setResult] = useState<Result<T> | null>(null)

  useEffect(() => {
    let alive = true
    load()
      .then((data) => {
        if (alive) setResult({ key, data, error: null })
      })
      .catch((err: unknown) => {
        if (alive) setResult((prev) => ({ key, data: prev?.data ?? null, error: toApiError(err) }))
      })
    return () => {
      alive = false
    }
    // `load` is re-created every render; `key` captures everything it depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  const reload = useCallback(() => setTick((t) => t + 1), [])
  return {
    data: result?.data ?? null,
    error: result?.key === key ? result.error : null,
    loading: result?.key !== key,
    reload,
  }
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message
  return 'Something went wrong.'
}
