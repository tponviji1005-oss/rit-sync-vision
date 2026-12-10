import type { ReactNode } from 'react'
import { useAuth } from '../../auth/AuthContext'

/** Full-screen layout for the laptop camera demo: no teacher navigation, made for a projector. */
export default function DemoLayout({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth()
  return (
    <div className="min-h-screen bg-[#0d0d0f] text-white">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-white/10 px-6 py-4">
        <div className="flex items-center gap-3">
          <span className="grid h-9 w-9 place-items-center rounded-lg bg-[#cd202c] text-sm font-bold">RS</span>
          <div>
            <h1 className="text-lg font-semibold">RIT-Sync Vision · Live demo</h1>
            <p className="text-xs text-gray-400">Software demo on this computer's camera. Production runs on classroom hardware.</p>
          </div>
        </div>
        <div className="flex items-center gap-3 text-sm">
          <span className="text-gray-400">{user?.full_name || user?.username}</span>
          <button type="button" onClick={logout} className="rounded-lg border border-white/10 px-3 py-1.5 hover:bg-white/10">
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-[1600px] p-4 md:p-6">{children}</main>
    </div>
  )
}
