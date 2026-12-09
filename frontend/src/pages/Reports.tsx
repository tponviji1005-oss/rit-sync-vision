import { useState } from 'react'
import { useAuth } from '../auth/AuthContext'
import {
  ApiView, Card, Field, Notice, PageHeader, Stat, inputClass, primaryButton,
} from '../components/ui/kit'
import { formatDateTime, downloadText } from '../utils/format'
import { errorMessage, useApi } from '../hooks/useApi'
import { api } from '../services/endpoints'
import type { StudentReport } from '../services/types'

export default function Reports() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
  const lists = useApi(async () => {
    const [sessions, students] = await Promise.all([api.sessions.list(), api.students.list()])
    return { sessions, students }
  })
  const audit = useApi(() => (isAdmin ? api.audit.list() : Promise.resolve([])), [isAdmin])
  const [sessionId, setSessionId] = useState('')
  const [studentId, setStudentId] = useState('')
  const [report, setReport] = useState<StudentReport | null>(null)
  const [error, setError] = useState('')

  async function exportSession() {
    setError('')
    try {
      downloadText(`attendance-${sessionId}.csv`, await api.reports.sessionCsv(sessionId))
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function loadStudent(id: string) {
    setStudentId(id)
    setReport(null)
    setError('')
    if (!id) return
    try {
      setReport(await api.reports.student(id))
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Reporting" title="Reports" subtitle="Exports and summaries from finalized attendance" />
      {error && <Notice tone="bad">{error}</Notice>}

      <ApiView loading={lists.loading && !lists.data} error={lists.error} onRetry={lists.reload}>
        <div className="grid gap-6 xl:grid-cols-2">
          <Card title="Session export" subtitle="CSV with every student’s status for one session">
            <div className="flex flex-wrap items-end gap-4 p-5">
              <div className="min-w-64 flex-1">
                <Field label="Session" htmlFor="report-session">
                  <select id="report-session" className={inputClass} value={sessionId} onChange={(e) => setSessionId(e.target.value)}>
                    <option value="">Choose a session…</option>
                    {(lists.data?.sessions ?? []).map((s) => (
                      <option key={s.session_id} value={s.session_id}>{s.session_id} · {formatDateTime(s.start_time)}</option>
                    ))}
                  </select>
                </Field>
              </div>
              <button type="button" className={primaryButton} disabled={!sessionId} onClick={() => void exportSession()}>
                Download CSV
              </button>
            </div>
          </Card>

          <Card title="Student summary" subtitle="Counts from teacher-finalized records only">
            <div className="space-y-4 p-5">
              <Field label="Student" htmlFor="report-student">
                <select id="report-student" className={inputClass} value={studentId} onChange={(e) => void loadStudent(e.target.value)}>
                  <option value="">Choose a student…</option>
                  {(lists.data?.students ?? []).map((s) => (
                    <option key={s.id} value={s.student_id}>{s.student_id} · {s.first_name} {s.last_name}</option>
                  ))}
                </select>
              </Field>
              {report && (
                <div className="grid grid-cols-2 gap-3">
                  <Stat label="Present" value={report.finalized_present} tone="good" />
                  <Stat label="Absent" value={report.finalized_absent} />
                  <Stat label="Awaiting review" value={report.awaiting_teacher_review} tone="warn" />
                  <Stat label="Attendance rate"
                    value={report.attendance_rate == null ? '—' : `${Math.round(report.attendance_rate * 100)}%`} />
                </div>
              )}
            </div>
          </Card>
        </div>
      </ApiView>

      {isAdmin && (
        <Card title="Audit log" subtitle="Latest 100 actions: finalization, corrections, enrollment and captures">
          <ApiView loading={audit.loading && !audit.data} error={audit.error} onRetry={audit.reload}
            empty={(audit.data ?? []).length === 0} emptyMessage="No audited actions yet.">
            <ul className="divide-y divide-white/10 text-sm">
              {(audit.data ?? []).map((a) => (
                <li key={a.id} className="grid gap-1 px-5 py-3 sm:grid-cols-[180px_220px_1fr]">
                  <span className="text-gray-400">{formatDateTime(a.created_at)}</span>
                  <span className="font-medium">{a.action}</span>
                  <span className="text-gray-400">{a.entity_type} {a.entity_id} · user {a.actor_id ?? '—'}</span>
                </li>
              ))}
            </ul>
          </ApiView>
        </Card>
      )}
    </div>
  )
}
