import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { setUnauthorizedHandler, tokenStore } from '../services/api'
import { api } from '../services/endpoints'
import type { User } from '../services/types'

type AuthValue = {
  user: User | null
  checking: boolean
  login: (username: string, password: string, remember: boolean) => Promise<void>
  loginDemo: () => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [checking, setChecking] = useState(() => tokenStore.get() !== null)

  const logout = useCallback(() => {
    tokenStore.clear()
    setUser(null)
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null))
    if (tokenStore.get()) {
      api
        .me()
        .then(setUser)
        .catch(() => tokenStore.clear())
        .finally(() => setChecking(false))
    }
    return () => setUnauthorizedHandler(null)
  }, [])

  const login = useCallback(async (username: string, password: string, remember: boolean) => {
    const { access_token } = await api.login(username, password)
    tokenStore.set(access_token, remember)
    setUser(await api.me())
  }, [])

  // One-click demo sign-in: offered only when the server runs with DEMO_MODE; kept for this tab only
  const loginDemo = useCallback(async () => {
    const { access_token } = await api.demoLogin()
    tokenStore.set(access_token, false)
    setUser(await api.me())
  }, [])

  const value = useMemo(
    () => ({ user, checking, login, loginDemo, logout }),
    [user, checking, login, loginDemo, logout],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
