import { useState } from 'react'
import type { FormEvent } from 'react'
import { useAuth } from '../auth/AuthContext'
import { ApiView, Card, Field, Notice, PageHeader, inputClass, primaryButton } from '../components/ui/kit'
import { errorMessage, useApi } from '../hooks/useApi'
import { api } from '../services/endpoints'

const emptyForm = { username: '', email: '', full_name: '', password: '', role: 'teacher' }

export default function Settings() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
  const users = useApi(() => (isAdmin ? api.users.list() : Promise.resolve([])), [isAdmin])
  const [form, setForm] = useState(emptyForm)
  const [notice, setNotice] = useState<{ tone: 'good' | 'bad'; text: string } | null>(null)
  const [busy, setBusy] = useState(false)

  async function createUser(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    try {
      await api.users.create({ ...form, username: form.username.trim(), email: form.email.trim(), full_name: form.full_name.trim() })
      setNotice({ tone: 'good', text: `Account ${form.username} created.` })
      setForm(emptyForm)
      users.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Administration" title="Settings" subtitle="User accounts and system information" />

      {!isAdmin && <Notice>Only administrators can manage accounts. Ask an administrator for changes.</Notice>}

      {isAdmin && (
        <div className="grid gap-6 xl:grid-cols-[1fr_1.2fr]">
          <Card title="Create an account">
            <form onSubmit={createUser} className="space-y-4 p-5">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Username" htmlFor="new-username">
                  <input id="new-username" required minLength={3} className={inputClass} value={form.username}
                    onChange={(e) => setForm({ ...form, username: e.target.value })} />
                </Field>
                <Field label="Role" htmlFor="new-role">
                  <select id="new-role" className={inputClass} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                    <option value="teacher">Teacher</option>
                    <option value="admin">Administrator</option>
                  </select>
                </Field>
              </div>
              <Field label="Full name" htmlFor="new-name">
                <input id="new-name" required className={inputClass} value={form.full_name}
                  onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
              </Field>
              <Field label="Email" htmlFor="new-email">
                <input id="new-email" type="email" required className={inputClass} value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })} />
              </Field>
              <Field label="Initial password (8+ characters)" htmlFor="new-password">
                <input id="new-password" type="password" required minLength={8} className={inputClass} value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })} />
              </Field>
              <button type="submit" className={primaryButton} disabled={busy}>Create account</button>
              {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
            </form>
          </Card>

          <Card title="Accounts">
            <ApiView loading={users.loading && !users.data} error={users.error} onRetry={users.reload}>
              <ul className="divide-y divide-white/10 text-sm">
                {(users.data ?? []).map((u) => (
                  <li key={u.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
                    <span>
                      <span className="font-medium">{u.full_name}</span>
                      <span className="text-gray-400"> · {u.username} · {u.email}</span>
                    </span>
                    <span className="rounded-full bg-white/10 px-3 py-1 text-xs capitalize text-gray-300">{u.role}</span>
                  </li>
                ))}
              </ul>
            </ApiView>
          </Card>
        </div>
      )}
    </div>
  )
}
