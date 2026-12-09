import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useAuth } from '../auth/AuthContext'
import {
  ApiView, Card, Field, Notice, PageHeader, inputClass, primaryButton, dangerButton,
} from '../components/ui/kit'
import { formatDateTime } from '../utils/format'
import { errorMessage, useApi } from '../hooks/useApi'
import { api } from '../services/endpoints'
import type { FaceStatus } from '../services/types'

const MAX_FILES = 5

export default function FaceRegistration() {
  const { user } = useAuth()
  const students = useApi(() => api.students.list())
  const [studentId, setStudentId] = useState('')
  const [status, setStatus] = useState<FaceStatus | null>(null)
  const [files, setFiles] = useState<File[]>([])
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<{ tone: 'good' | 'bad'; text: string } | null>(null)

  const active = (students.data ?? []).filter((s) => s.is_active)

  useEffect(() => {
    if (!studentId) return
    let alive = true
    api.face.status(studentId)
      .then((s) => alive && setStatus(s))
      .catch(() => alive && setStatus(null))
    return () => {
      alive = false
    }
  }, [studentId])

  async function enroll(e: FormEvent) {
    e.preventDefault()
    if (!studentId || files.length === 0 || !consent) return
    setBusy(true)
    setNotice(null)
    try {
      const result = await api.face.enroll(studentId, files)
      setStatus(result)
      setFiles([])
      setConsent(false)
      setNotice({ tone: 'good', text: result.message ?? 'Face enrolled.' })
      students.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    } finally {
      setBusy(false)
    }
  }

  async function revoke() {
    if (!window.confirm('Delete this student’s face template? They will need to enroll again.')) return
    try {
      setStatus(await api.face.revoke(studentId))
      setNotice({ tone: 'good', text: 'Face template deleted.' })
      students.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Biometric enrollment" title="Face Registration"
        subtitle="Create a protected face template from consented photos" />

      <ApiView loading={students.loading && !students.data} error={students.error} onRetry={students.reload}
        empty={active.length === 0} emptyMessage="Add students first, on the Students page.">
        <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
          <Card title="Enroll a student">
            <form onSubmit={enroll} className="space-y-5 p-5">
              <Field label="Student" htmlFor="face-student">
                <select id="face-student" className={inputClass} value={studentId}
                  onChange={(e) => { setStudentId(e.target.value); setNotice(null); setStatus(null) }}>
                  <option value="">Choose a student…</option>
                  {active.map((s) => (
                    <option key={s.id} value={s.student_id}>
                      {s.student_id} · {s.first_name} {s.last_name}{s.is_enrolled ? ' (enrolled)' : ''}
                    </option>
                  ))}
                </select>
              </Field>

              <Field label={`Photos (1-${MAX_FILES}, one face each, 5 MB max)`} htmlFor="face-files">
                <input id="face-files" type="file" accept="image/*" multiple className={inputClass}
                  onChange={(e) => setFiles(Array.from(e.target.files ?? []).slice(0, MAX_FILES))} />
              </Field>
              {files.length > 0 && <p className="text-sm text-gray-400">{files.length} photo(s) selected</p>}

              <label className="flex items-start gap-2 text-sm text-gray-300">
                <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)}
                  className="mt-1 size-4 accent-[#cd202c]" />
                The student has given consent for face-based attendance, and these photos are authorized for enrollment.
              </label>

              <button type="submit" className={primaryButton} disabled={busy || !studentId || files.length === 0 || !consent}>
                {busy ? 'Enrolling…' : 'Enroll face'}
              </button>
              {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
            </form>
          </Card>

          <Card title="Enrollment status">
            <div className="space-y-3 p-5 text-sm">
              {!studentId && <p className="text-gray-400">Choose a student to see their status.</p>}
              {studentId && status && (
                <>
                  <p>
                    <span className={`rounded-full px-3 py-1 text-xs ${status.is_enrolled ? 'bg-emerald-500/15 text-emerald-200' : 'bg-white/10 text-gray-300'}`}>
                      {status.is_enrolled ? 'Enrolled' : 'Not enrolled'}
                    </span>
                  </p>
                  {status.is_enrolled && (
                    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-gray-300">
                      <dt className="text-gray-500">Enrolled</dt><dd>{formatDateTime(status.enrolled_at)}</dd>
                      <dt className="text-gray-500">Photos used</dt><dd>{status.images_used ?? '—'}</dd>
                      <dt className="text-gray-500">Model</dt><dd className="break-all">{status.model_version}</dd>
                    </dl>
                  )}
                  {status.is_enrolled && user?.role === 'admin' && (
                    <button type="button" className={dangerButton} onClick={() => void revoke()}>
                      Delete template (consent withdrawn)
                    </button>
                  )}
                </>
              )}
            </div>
            <p className="border-t border-white/10 p-5 text-xs leading-5 text-gray-500">
              Photos are processed in memory and never stored. Only an encrypted template is kept, and it can be
              deleted at any time.
            </p>
          </Card>
        </div>
      </ApiView>
    </div>
  )
}
