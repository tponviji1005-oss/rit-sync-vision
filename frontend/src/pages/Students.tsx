import { useState } from 'react'
import type { FormEvent } from 'react'
import { useAuth } from '../auth/AuthContext'
import {
  ApiView, Card, Field, Modal, Notice, PageHeader, dangerButton, inputClass, primaryButton, secondaryButton, smallButton,
} from '../components/ui/kit'
import { errorMessage, useApi } from '../hooks/useApi'
import { api } from '../services/endpoints'
import type { Student } from '../services/types'

type Form = { student_id: string; first_name: string; last_name: string; email: string }
const emptyForm: Form = { student_id: '', first_name: '', last_name: '', email: '' }
const filters = ['All students', 'Face enrolled', 'Not enrolled', 'Inactive'] as const

export default function Students() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
  const students = useApi(() => api.students.list())
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState<(typeof filters)[number]>('All students')
  const [edit, setEdit] = useState<{ existing: Student | null; form: Form } | null>(null)
  const [notice, setNotice] = useState<{ tone: 'good' | 'bad'; text: string } | null>(null)
  const [busy, setBusy] = useState(false)

  const rows = (students.data ?? [])
    .filter((s) =>
      filter === 'Face enrolled' ? s.is_enrolled && s.is_active
        : filter === 'Not enrolled' ? !s.is_enrolled && s.is_active
          : filter === 'Inactive' ? !s.is_active
            : true,
    )
    .filter((s) => `${s.student_id} ${s.first_name} ${s.last_name} ${s.email ?? ''}`.toLowerCase().includes(search.toLowerCase()))

  async function save(e: FormEvent) {
    e.preventDefault()
    if (!edit) return
    setBusy(true)
    const f = edit.form
    try {
      if (edit.existing) {
        await api.students.update(edit.existing.student_id, {
          first_name: f.first_name.trim(), last_name: f.last_name.trim(), email: f.email.trim() || null,
        })
        setNotice({ tone: 'good', text: 'Student updated.' })
      } else {
        await api.students.create({
          student_id: f.student_id.trim(), first_name: f.first_name.trim(), last_name: f.last_name.trim(),
          email: f.email.trim() || null,
        })
        setNotice({ tone: 'good', text: 'Student added. Enroll their face in Face Registration.' })
      }
      setEdit(null)
      students.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    } finally {
      setBusy(false)
    }
  }

  async function remove(s: Student) {
    if (!window.confirm(`Remove ${s.first_name} ${s.last_name} (${s.student_id})?`)) return
    try {
      await api.students.remove(s.student_id)
      setNotice({ tone: 'good', text: 'Student removed.' })
      students.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Roster" title="Students" subtitle="Registered students and their face enrollment" />
      {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}

      <Card
        title="Student list"
        actions={
          <div className="flex w-full flex-wrap gap-3 sm:w-auto">
            <select aria-label="Filter students" value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)}
              className={`${inputClass} sm:w-44`}>
              {filters.map((f) => <option key={f}>{f}</option>)}
            </select>
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search students…"
              aria-label="Search students" className={`${inputClass} sm:w-56`} />
            {isAdmin && (
              <button type="button" className={primaryButton} onClick={() => setEdit({ existing: null, form: emptyForm })}>
                + Add student
              </button>
            )}
          </div>
        }
      >
        <ApiView loading={students.loading && !students.data} error={students.error} onRetry={students.reload}
          empty={rows.length === 0} emptyMessage={students.data?.length ? 'No matching students.' : 'No students yet.'}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="bg-white/5 text-gray-400">
                <tr>
                  <th className="px-5 py-3 font-medium">Student ID</th>
                  <th className="px-5 py-3 font-medium">Name</th>
                  <th className="px-5 py-3 font-medium">Email</th>
                  <th className="px-5 py-3 font-medium">Face</th>
                  <th className="px-5 py-3 font-medium">Status</th>
                  {isAdmin && <th className="px-5 py-3 font-medium">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-white/10">
                {rows.map((s) => (
                  <tr key={s.id} className="text-gray-200">
                    <td className="px-5 py-4 font-medium">{s.student_id}</td>
                    <td className="px-5 py-4">{s.first_name} {s.last_name}</td>
                    <td className="px-5 py-4 text-gray-400">{s.email ?? '—'}</td>
                    <td className="px-5 py-4">
                      <span className={`rounded-full px-3 py-1 text-xs ${s.is_enrolled ? 'bg-emerald-500/15 text-emerald-200' : 'bg-white/10 text-gray-300'}`}>
                        {s.is_enrolled ? 'Enrolled' : 'Not enrolled'}
                      </span>
                    </td>
                    <td className="px-5 py-4 text-gray-400">{s.is_active ? 'Active' : 'Inactive'}</td>
                    {isAdmin && (
                      <td className="px-5 py-4">
                        <div className="flex gap-2">
                          <button type="button" className={smallButton} onClick={() => setEdit({
                            existing: s,
                            form: { student_id: s.student_id, first_name: s.first_name, last_name: s.last_name, email: s.email ?? '' },
                          })}>Edit</button>
                          <button type="button" className={dangerButton} onClick={() => void remove(s)}>Delete</button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ApiView>
      </Card>

      {edit && (
        <Modal title={edit.existing ? 'Edit student' : 'Add a student'} onClose={() => setEdit(null)}>
          <form onSubmit={save} className="space-y-4">
            <Field label="Student ID" htmlFor="student-id">
              <input id="student-id" required disabled={!!edit.existing} className={inputClass} value={edit.form.student_id}
                placeholder="e.g. RIT2026CS001"
                onChange={(e) => setEdit({ ...edit, form: { ...edit.form, student_id: e.target.value } })} />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="First name" htmlFor="first-name">
                <input id="first-name" required className={inputClass} value={edit.form.first_name}
                  onChange={(e) => setEdit({ ...edit, form: { ...edit.form, first_name: e.target.value } })} />
              </Field>
              <Field label="Last name" htmlFor="last-name">
                <input id="last-name" required className={inputClass} value={edit.form.last_name}
                  onChange={(e) => setEdit({ ...edit, form: { ...edit.form, last_name: e.target.value } })} />
              </Field>
            </div>
            <Field label="Email (optional)" htmlFor="student-email">
              <input id="student-email" type="email" className={inputClass} value={edit.form.email}
                onChange={(e) => setEdit({ ...edit, form: { ...edit.form, email: e.target.value } })} />
            </Field>
            <div className="flex justify-end gap-3 pt-2">
              <button type="button" className={secondaryButton} onClick={() => setEdit(null)}>Cancel</button>
              <button type="submit" className={primaryButton} disabled={busy}>Save</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
