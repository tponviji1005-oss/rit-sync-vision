import { useState } from 'react'
import type { Navigate } from '../App'
import {
  ApiView, Card, Field, PageHeader, StatusBadge, inputClass, smallButton,
} from '../components/ui/kit'
import { formatDateTime, downloadText } from '../utils/format'
import { errorMessage, useApi } from '../hooks/useApi'
import { api } from '../services/endpoints'
import type { AttendanceRecord } from '../services/types'

export default function AttendanceRecords({ navigate }: { navigate: Navigate }) {
  const data = useApi(async () => {
    const [sessions, classrooms, subjects, students] = await Promise.all([
      api.sessions.list(), api.classrooms.list(), api.subjects.list(), api.students.list(),
    ])
    return { sessions, classrooms, subjects, students }
  })
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [studentId, setStudentId] = useState('')
  const [history, setHistory] = useState<AttendanceRecord[] | null>(null)
  const [historyError, setHistoryError] = useState('')
  const [csvError, setCsvError] = useState('')

  const room = (id: number) => data.data?.classrooms.find((c) => c.id === id)?.room_number ?? id
  const subject = (id: number) => data.data?.subjects.find((s) => s.id === id)?.subject_code ?? id
  const sessions = (data.data?.sessions ?? []).filter((s) => statusFilter === 'ALL' || s.status === statusFilter)

  async function loadHistory(id: string) {
    setStudentId(id)
    setHistory(null)
    setHistoryError('')
    if (!id) return
    try {
      setHistory(await api.attendance.studentHistory(id))
    } catch (err) {
      setHistoryError(errorMessage(err))
    }
  }

  async function exportCsv(sessionId: string) {
    setCsvError('')
    try {
      downloadText(`attendance-${sessionId}.csv`, await api.reports.sessionCsv(sessionId))
    } catch (err) {
      setCsvError(errorMessage(err))
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="History" title="Attendance Records" subtitle="Past sessions and each student’s history" />

      <ApiView loading={data.loading && !data.data} error={data.error} onRetry={data.reload}>
        <Card
          title="Sessions"
          actions={
            <select aria-label="Filter by status" className={`${inputClass} sm:w-44`} value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}>
              {['ALL', 'ACTIVE', 'COMPLETED', 'CANCELLED', 'EXPIRED'].map((s) => <option key={s}>{s}</option>)}
            </select>
          }
        >
          {csvError && <p role="alert" className="px-5 pt-4 text-sm text-red-200">{csvError}</p>}
          {sessions.length === 0 ? (
            <p className="p-5 text-sm text-gray-400">No sessions.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-left text-sm">
                <thead className="bg-white/5 text-gray-400">
                  <tr>
                    <th className="px-5 py-3 font-medium">Session</th>
                    <th className="px-5 py-3 font-medium">Started</th>
                    <th className="px-5 py-3 font-medium">Room</th>
                    <th className="px-5 py-3 font-medium">Subject</th>
                    <th className="px-5 py-3 font-medium">Status</th>
                    <th className="px-5 py-3 font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/10">
                  {sessions.map((s) => (
                    <tr key={s.session_id} className="text-gray-200">
                      <td className="px-5 py-4 font-medium">{s.session_id}</td>
                      <td className="px-5 py-4">{formatDateTime(s.start_time)}</td>
                      <td className="px-5 py-4">{room(s.classroom_id)}</td>
                      <td className="px-5 py-4">{subject(s.subject_id)}</td>
                      <td className="px-5 py-4 text-gray-400">{s.status}</td>
                      <td className="px-5 py-4">
                        <div className="flex gap-2">
                          <button type="button" className={smallButton} onClick={() => navigate('Attendance Review', s.session_id)}>
                            Open
                          </button>
                          <button type="button" className={smallButton} onClick={() => void exportCsv(s.session_id)}>
                            CSV
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card title="Student history">
          <div className="p-5">
            <div className="max-w-md">
              <Field label="Student" htmlFor="history-student">
                <select id="history-student" className={inputClass} value={studentId} onChange={(e) => void loadHistory(e.target.value)}>
                  <option value="">Choose a student…</option>
                  {(data.data?.students ?? []).map((s) => (
                    <option key={s.id} value={s.student_id}>{s.student_id} · {s.first_name} {s.last_name}</option>
                  ))}
                </select>
              </Field>
            </div>
            {historyError && <p role="alert" className="mt-4 text-sm text-red-200">{historyError}</p>}
            {history && history.length === 0 && <p className="mt-4 text-sm text-gray-400">No records for this student yet.</p>}
            {history && history.length > 0 && (
              <ul className="mt-4 divide-y divide-white/10 text-sm">
                {history.map((r) => (
                  <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                    <span>{r.session_code} · {formatDateTime(r.created_at)}</span>
                    <StatusBadge status={r.status} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Card>
      </ApiView>
    </div>
  )
}
