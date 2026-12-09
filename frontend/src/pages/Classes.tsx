import { useState } from 'react'
import type { FormEvent } from 'react'
import { useAuth } from '../auth/AuthContext'
import {
  ApiView, Card, Field, Modal, Notice, PageHeader, dangerButton, inputClass, primaryButton, secondaryButton, smallButton,
} from '../components/ui/kit'
import { errorMessage, useApi } from '../hooks/useApi'
import { api } from '../services/endpoints'
import type { Classroom, Subject } from '../services/types'

type RoomForm = { room_number: string; name: string; capacity: string; camera_stream_url: string }
type SubjectForm = { subject_code: string; name: string; department: string; description: string }

const emptyRoom: RoomForm = { room_number: '', name: '', capacity: '60', camera_stream_url: '' }
const emptySubject: SubjectForm = { subject_code: '', name: '', department: '', description: '' }

export default function Classes() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
  const rooms = useApi(() => api.classrooms.list())
  const subjects = useApi(() => api.subjects.list())
  const [search, setSearch] = useState('')
  const [notice, setNotice] = useState<{ tone: 'good' | 'bad'; text: string } | null>(null)
  const [roomEdit, setRoomEdit] = useState<{ id: number | null; form: RoomForm } | null>(null)
  const [subjectEdit, setSubjectEdit] = useState<{ id: number | null; form: SubjectForm } | null>(null)
  const [busy, setBusy] = useState(false)

  const q = search.toLowerCase()
  const roomRows = (rooms.data ?? []).filter((r) => `${r.room_number} ${r.name}`.toLowerCase().includes(q))
  const subjectRows = (subjects.data ?? []).filter((s) =>
    `${s.subject_code} ${s.name} ${s.department ?? ''}`.toLowerCase().includes(q),
  )

  async function run(action: () => Promise<unknown>, ok: string, after: () => void) {
    setBusy(true)
    try {
      await action()
      setNotice({ tone: 'good', text: ok })
      after()
      return true
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
      return false
    } finally {
      setBusy(false)
    }
  }

  async function saveRoom(e: FormEvent) {
    e.preventDefault()
    if (!roomEdit) return
    const f = roomEdit.form
    const body: Partial<Classroom> = {
      room_number: f.room_number.trim(),
      name: f.name.trim(),
      capacity: Number(f.capacity) || null,
      camera_stream_url: f.camera_stream_url.trim() || null,
    }
    const done = await run(
      () => (roomEdit.id ? api.classrooms.update(roomEdit.id, body) : api.classrooms.create(body)),
      roomEdit.id ? 'Classroom updated.' : 'Classroom added.',
      rooms.reload,
    )
    if (done) setRoomEdit(null)
  }

  async function saveSubject(e: FormEvent) {
    e.preventDefault()
    if (!subjectEdit) return
    const f = subjectEdit.form
    const body: Partial<Subject> = {
      subject_code: f.subject_code.trim(),
      name: f.name.trim(),
      department: f.department.trim() || null,
      description: f.description.trim() || null,
    }
    const done = await run(
      () => (subjectEdit.id ? api.subjects.update(subjectEdit.id, body) : api.subjects.create(body)),
      subjectEdit.id ? 'Subject updated.' : 'Subject added.',
      subjects.reload,
    )
    if (done) setSubjectEdit(null)
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Academic setup"
        title="Classrooms & Subjects"
        subtitle="Rooms with their cameras, and the subjects taught in them"
        aside={
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search…"
            aria-label="Search classrooms and subjects"
            className={`${inputClass} sm:w-64`}
          />
        }
      />

      {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
      {!isAdmin && <Notice>Only administrators can add, edit or remove classrooms and subjects.</Notice>}

      <Card
        title="Classrooms"
        actions={
          isAdmin && (
            <button type="button" className={primaryButton} onClick={() => setRoomEdit({ id: null, form: emptyRoom })}>
              + Add classroom
            </button>
          )
        }
      >
        <ApiView loading={rooms.loading && !rooms.data} error={rooms.error} onRetry={rooms.reload}
          empty={roomRows.length === 0} emptyMessage={search ? 'No matching classrooms.' : 'No classrooms yet.'}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="bg-white/5 text-gray-400">
                <tr>
                  <th className="px-5 py-3 font-medium">Room</th>
                  <th className="px-5 py-3 font-medium">Name</th>
                  <th className="px-5 py-3 font-medium">Capacity</th>
                  <th className="px-5 py-3 font-medium">Camera</th>
                  {isAdmin && <th className="px-5 py-3 font-medium">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-white/10">
                {roomRows.map((r) => (
                  <tr key={r.id} className="text-gray-200">
                    <td className="px-5 py-4 font-medium">{r.room_number}</td>
                    <td className="px-5 py-4">{r.name}</td>
                    <td className="px-5 py-4">{r.capacity ?? '—'}</td>
                    <td className="px-5 py-4 text-gray-400">{r.camera_stream_url ? 'Configured' : 'Default camera'}</td>
                    {isAdmin && (
                      <td className="px-5 py-4">
                        <div className="flex gap-2">
                          <button type="button" className={smallButton} onClick={() => setRoomEdit({
                            id: r.id,
                            form: {
                              room_number: r.room_number, name: r.name, capacity: String(r.capacity ?? ''),
                              camera_stream_url: r.camera_stream_url ?? '',
                            },
                          })}>Edit</button>
                          <button type="button" className={dangerButton} disabled={busy} onClick={() => {
                            if (window.confirm(`Remove classroom ${r.room_number}?`)) {
                              void run(() => api.classrooms.remove(r.id), 'Classroom removed.', rooms.reload)
                            }
                          }}>Delete</button>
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

      <Card
        title="Subjects"
        actions={
          isAdmin && (
            <button type="button" className={primaryButton} onClick={() => setSubjectEdit({ id: null, form: emptySubject })}>
              + Add subject
            </button>
          )
        }
      >
        <ApiView loading={subjects.loading && !subjects.data} error={subjects.error} onRetry={subjects.reload}
          empty={subjectRows.length === 0} emptyMessage={search ? 'No matching subjects.' : 'No subjects yet.'}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="bg-white/5 text-gray-400">
                <tr>
                  <th className="px-5 py-3 font-medium">Code</th>
                  <th className="px-5 py-3 font-medium">Name</th>
                  <th className="px-5 py-3 font-medium">Department</th>
                  {isAdmin && <th className="px-5 py-3 font-medium">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-white/10">
                {subjectRows.map((s) => (
                  <tr key={s.id} className="text-gray-200">
                    <td className="px-5 py-4 font-medium">{s.subject_code}</td>
                    <td className="px-5 py-4">{s.name}</td>
                    <td className="px-5 py-4">{s.department ?? '—'}</td>
                    {isAdmin && (
                      <td className="px-5 py-4">
                        <div className="flex gap-2">
                          <button type="button" className={smallButton} onClick={() => setSubjectEdit({
                            id: s.id,
                            form: {
                              subject_code: s.subject_code, name: s.name, department: s.department ?? '',
                              description: s.description ?? '',
                            },
                          })}>Edit</button>
                          <button type="button" className={dangerButton} disabled={busy} onClick={() => {
                            if (window.confirm(`Remove subject ${s.subject_code}?`)) {
                              void run(() => api.subjects.remove(s.id), 'Subject removed.', subjects.reload)
                            }
                          }}>Delete</button>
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

      {roomEdit && (
        <Modal title={roomEdit.id ? 'Edit classroom' : 'Add a classroom'} onClose={() => setRoomEdit(null)}>
          <form onSubmit={saveRoom} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Room number" htmlFor="room-number">
                <input id="room-number" required className={inputClass} value={roomEdit.form.room_number}
                  onChange={(e) => setRoomEdit({ ...roomEdit, form: { ...roomEdit.form, room_number: e.target.value } })} />
              </Field>
              <Field label="Capacity" htmlFor="room-capacity">
                <input id="room-capacity" type="number" min="1" className={inputClass} value={roomEdit.form.capacity}
                  onChange={(e) => setRoomEdit({ ...roomEdit, form: { ...roomEdit.form, capacity: e.target.value } })} />
              </Field>
            </div>
            <Field label="Name" htmlFor="room-name">
              <input id="room-name" required className={inputClass} value={roomEdit.form.name}
                onChange={(e) => setRoomEdit({ ...roomEdit, form: { ...roomEdit.form, name: e.target.value } })} />
            </Field>
            <Field label="Camera stream URL (optional, e.g. rtsp://…)" htmlFor="room-camera">
              <input id="room-camera" className={inputClass} value={roomEdit.form.camera_stream_url}
                onChange={(e) => setRoomEdit({ ...roomEdit, form: { ...roomEdit.form, camera_stream_url: e.target.value } })} />
            </Field>
            <div className="flex justify-end gap-3 pt-2">
              <button type="button" className={secondaryButton} onClick={() => setRoomEdit(null)}>Cancel</button>
              <button type="submit" className={primaryButton} disabled={busy}>Save</button>
            </div>
          </form>
        </Modal>
      )}

      {subjectEdit && (
        <Modal title={subjectEdit.id ? 'Edit subject' : 'Add a subject'} onClose={() => setSubjectEdit(null)}>
          <form onSubmit={saveSubject} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Subject code" htmlFor="subject-code">
                <input id="subject-code" required className={inputClass} value={subjectEdit.form.subject_code}
                  onChange={(e) => setSubjectEdit({ ...subjectEdit, form: { ...subjectEdit.form, subject_code: e.target.value } })} />
              </Field>
              <Field label="Department" htmlFor="subject-dept">
                <input id="subject-dept" className={inputClass} value={subjectEdit.form.department}
                  onChange={(e) => setSubjectEdit({ ...subjectEdit, form: { ...subjectEdit.form, department: e.target.value } })} />
              </Field>
            </div>
            <Field label="Name" htmlFor="subject-name">
              <input id="subject-name" required className={inputClass} value={subjectEdit.form.name}
                onChange={(e) => setSubjectEdit({ ...subjectEdit, form: { ...subjectEdit.form, name: e.target.value } })} />
            </Field>
            <Field label="Description (optional)" htmlFor="subject-desc">
              <input id="subject-desc" className={inputClass} value={subjectEdit.form.description}
                onChange={(e) => setSubjectEdit({ ...subjectEdit, form: { ...subjectEdit.form, description: e.target.value } })} />
            </Field>
            <div className="flex justify-end gap-3 pt-2">
              <button type="button" className={secondaryButton} onClick={() => setSubjectEdit(null)}>Cancel</button>
              <button type="submit" className={primaryButton} disabled={busy}>Save</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
