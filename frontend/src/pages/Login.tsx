import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useAuth } from '../auth/AuthContext'
import { errorMessage } from '../hooks/useApi'
import { api } from '../services/endpoints'

export default function Login() {
  const { login, loginDemo } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [rememberMe, setRememberMe] = useState(true)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState<'form' | 'demo' | null>(null)
  const [demoEnabled, setDemoEnabled] = useState(false)

  // The demo button only appears when the server runs with DEMO_MODE (never in production)
  useEffect(() => {
    let alive = true
    api
      .demoAvailable()
      .then(({ enabled }) => alive && setDemoEnabled(enabled))
      .catch(() => alive && setDemoEnabled(false))
    return () => {
      alive = false
    }
  }, [])

  async function handleDemo() {
    setBusy('demo')
    setMessage('')
    try {
      await loginDemo()
    } catch (err) {
      setMessage(errorMessage(err))
      setBusy(null)
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!username.trim() || !password) {
      setMessage('Enter your username or email and your password.')
      return
    }
    setBusy('form')
    setMessage('')
    try {
      await login(username.trim(), password, rememberMe)
    } catch (err) {
      setMessage(errorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-[#0d0d0f] px-4 py-10 text-white">
      <section className="w-full max-w-md rounded-2xl border border-white/10 bg-[#18181b] p-8 shadow-xl">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 grid size-14 place-items-center rounded-2xl bg-[#cd202c] text-2xl font-bold">
            R
          </div>
          <h1 className="text-3xl font-semibold">RIT-Sync Vision</h1>
          <p className="mt-2 text-sm text-gray-400">Classroom Edge AI Attendance System</p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-5">
          <label className="block space-y-2">
            <span className="text-sm text-gray-300">Username or email</span>
            <input
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              placeholder="teacher@rit.ac.in"
              className="w-full rounded-lg border border-white/10 bg-[#0d0d0f] px-4 py-3 text-white placeholder:text-gray-600"
            />
          </label>

          <label className="block space-y-2">
            <span className="text-sm text-gray-300">Password</span>
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Enter your password"
              className="w-full rounded-lg border border-white/10 bg-[#0d0d0f] px-4 py-3 text-white placeholder:text-gray-600"
            />
          </label>

          <label className="flex items-center gap-2 text-sm text-gray-300">
            <input
              type="checkbox"
              checked={rememberMe}
              onChange={(event) => setRememberMe(event.target.checked)}
              className="size-4 accent-[#cd202c]"
            />
            Remember me on this device
          </label>

          <button
            type="submit"
            disabled={busy !== null}
            className="w-full rounded-lg bg-[#cd202c] px-4 py-3 font-medium text-white hover:bg-red-700 disabled:opacity-50"
          >
            {busy === 'form' ? 'Signing in…' : 'Sign in'}
          </button>

          {message && (
            <p className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-200" role="alert">
              {message}
            </p>
          )}
        </form>

        {demoEnabled && (
          <div className="mt-6">
            <div className="mb-4 flex items-center gap-3 text-xs text-gray-500">
              <span className="h-px flex-1 bg-white/10" />
              or
              <span className="h-px flex-1 bg-white/10" />
            </div>
            <button
              type="button"
              onClick={handleDemo}
              disabled={busy !== null}
              className="w-full rounded-lg border border-white/15 bg-transparent px-4 py-3 font-medium text-white hover:bg-white/5 disabled:opacity-50"
            >
              {busy === 'demo' ? 'Opening the demo…' : 'Try the demo'}
            </button>
            <p className="mt-2 text-center text-xs text-gray-500">
              Uses this computer's camera. No account needed.
            </p>
          </div>
        )}

        <p className="mt-6 text-center text-xs text-gray-500">
          Accounts are created by an administrator.
        </p>
      </section>
    </main>
  )
}
