import { useState } from 'react'
import {
  ApiView, Card, Field, Modal, Notice, PageHeader, Stat, StatusBadge, inputClass, primaryButton, secondaryButton, smallButton,
} from '../components/ui/kit'
import { errorMessage, useApi } from '../hooks/useApi'
import { api } from '../services/endpoints'
import type { AttendanceRecord } from '../services/types'

type Decision = 'PRESENT' | 'ABSENT'

export default function AttendanceReview({ initialSession }: { initialSession?: string }) {
  const sessions = useApi(() => api.sessions.list())
  const students = useApi(() => api.students.list())
  const [sessionId, setSessionId] = useState(initialSession ?? '')
  const summary = useApi(
    () => (sessionId ? api.attendance.session(sessionId) : Promise.resolve(null)),
    [sessionId],
  )
  const [decisions, setDecisions] = useState<Record<string, Decision>>({})
  const [notice, setNotice] = useState<{ tone: 'good' | 'bad'; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [correcting, setCorrecting] = useState<{ record: AttendanceRecord; status: Decision; notes: string } | null>(null)

  const names = Object.fromEntries((students.data ?? []).map((s) => [s.student_id, `${s.first_name} ${s.last_name}`]))
  const records = summary.data?.records ?? []
  const pending = records.filter((r) => !r.is_finalized)
  const decidedCount = pending.filter((r) => decisions[r.student_institutional_id]).length

  function acceptCandidates() {
    const next = { ...decisions }
    for (const r of pending) if (r.status === 'PRESENT_CANDIDATE') next[r.student_institutional_id] = 'PRESENT'
    setDecisions(next)
  }

  async function finalize() {
    const list = pending
      .filter((r) => decisions[r.student_institutional_id])
      .map((r) => ({ student_id: r.student_institutional_id, status: decisions[r.student_institutional_id] }))
    if (list.length === 0) return
    setBusy(true)
    try {
      await api.attendance.finalize(sessionId, list)
      setNotice({ tone: 'good', text: `${list.length} record(s) finalized.` })
      setDecisions({})
      summary.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    } finally {
      setBusy(false)
    }
  }

  async function saveCorrection() {
    if (!correcting) return
    setBusy(true)
    try {
      await api.attendance.correct(correcting.record.id, correcting.status, correcting.notes)
      setNotice({ tone: 'good', text: 'Record corrected and logged in the audit trail.' })
      setCorrecting(null)
      summary.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    } finally {
      setBusy(false)
    }
  }

  const decisionButton = (r: AttendanceRecord, value: Decision) => {
    const chosen = decisions[r.student_institutional_id] === value
    const tone = value === 'PRESENT'
      ? chosen ? 'bg-green-600 text-white' : 'bg-green-500/15 text-green-300 hover:bg-green-500/25'
      : chosen ? 'bg-red-600 text-white' : 'bg-red-500/10 text-red-300 hover:bg-red-500/20'
    return (
      <button type="button" aria-pressed={chosen} className={`rounded-md px-3 py-2 text-xs ${tone}`}
        onClick={() => setDecisions({ ...decisions, [r.student_institutional_id]: value })}>
        {value === 'PRESENT' ? 'Present' : 'Absent'}
      </button>
    )
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Teacher confirmation" title="Attendance Review"
        subtitle="AI results are proposals. You decide and finalize every record." />

      <Card>
        <div className="flex flex-wrap items-end gap-4 p-5">
          <div className="min-w-72">
            <Field label="Session" htmlFor="review-session">
              <select id="review-session" className={inputClass} value={sessionId} onChange={(e) => {
                setSessionId(e.target.value)
                setDecisions({})
                setNotice(null)
              }}>
                <option value="">Choose a session…</option>
                {(sessions.data ?? []).map((s) => (
                  <option key={s.session_id} value={s.session_id}>
                    {s.session_id} · {new Date(s.start_time).toLocaleString()} · {s.status}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          {sessionId && (
            <button type="button" className={secondaryButton} onClick={summary.reload}>Refresh</button>
          )}
        </div>
      </Card>

      {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}

      {sessionId && (
        <ApiView loading={summary.loading && !summary.data} error={summary.error} onRetry={summary.reload}
          empty={records.length === 0} emptyMessage="No students on the roster.">
          {summary.data && (
            <>
              <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
                <Stat label="Present candidates" value={summary.data.present_candidates} tone="good" />
                <Stat label="Needs review" value={summary.data.needs_review} tone="warn" />
                <Stat label="Not observed" value={summary.data.not_observed} tone="muted" />
                <Stat label="Finalized present" value={summary.data.finalized_present} />
                <Stat label="Finalized absent" value={summary.data.finalized_absent} />
              </section>

              <Card
                title="Records"
                subtitle={`${pending.length} awaiting your decision`}
                actions={
                  <button type="button" className={secondaryButton} onClick={acceptCandidates}
                    disabled={!pending.some((r) => r.status === 'PRESENT_CANDIDATE')}>
                    Mark all present candidates as present
                  </button>
                }
              >
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[820px] text-left text-sm">
                    <thead className="bg-white/5 text-gray-300">
                      <tr>
                        <th className="px-5 py-4">Student ID</th>
                        <th className="px-5 py-4">Student</th>
                        <th className="px-5 py-4">AI confidence</th>
                        <th className="px-5 py-4">Status</th>
                        <th className="px-5 py-4">Your decision</th>
                      </tr>
                    </thead>
                    <tbody>
                      {records.map((r) => (
                        <tr key={r.student_institutional_id} className="border-t border-white/10">
                          <td className="px-5 py-4">{r.student_institutional_id}</td>
                          <td className="px-5 py-4 font-medium">{names[r.student_institutional_id] ?? '—'}</td>
                          <td className="px-5 py-4">{r.confidence == null ? '—' : `${Math.round(r.confidence * 100)}%`}</td>
                          <td className="px-5 py-4"><StatusBadge status={r.status} /></td>
                          <td className="px-5 py-4">
                            {r.is_finalized ? (
                              <button type="button" className={smallButton} disabled={r.id === 0}
                                onClick={() => setCorrecting({ record: r, status: r.status === 'PRESENT' ? 'ABSENT' : 'PRESENT', notes: '' })}>
                                Correct…
                              </button>
                            ) : (
                              <div className="flex gap-2">{decisionButton(r, 'PRESENT')}{decisionButton(r, 'ABSENT')}</div>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-4 border-t border-white/10 p-5">
                  <p className="text-sm text-gray-500">
                    “Not observed” means the camera had no evidence; it is not an absence until you decide.
                  </p>
                  <button type="button" className={primaryButton} disabled={busy || decidedCount === 0}
                    onClick={() => void finalize()}>
                    Finalize {decidedCount || ''} record{decidedCount === 1 ? '' : 's'}
                  </button>
                </div>
              </Card>
            </>
          )}
        </ApiView>
      )}

      {correcting && (
        <Modal title="Correct a finalized record" subtitle={`${correcting.record.student_institutional_id} · the change is audited`}
          onClose={() => setCorrecting(null)}>
          <div className="space-y-4">
            <Field label="New status" htmlFor="correct-status">
              <select id="correct-status" className={inputClass} value={correcting.status}
                onChange={(e) => setCorrecting({ ...correcting, status: e.target.value as Decision })}>
                <option value="PRESENT">Present</option>
                <option value="ABSENT">Absent</option>
              </select>
            </Field>
            <Field label="Reason (required)" htmlFor="correct-notes">
              <input id="correct-notes" className={inputClass} value={correcting.notes}
                onChange={(e) => setCorrecting({ ...correcting, notes: e.target.value })} />
            </Field>
            <div className="flex justify-end gap-3">
              <button type="button" className={secondaryButton} onClick={() => setCorrecting(null)}>Cancel</button>
              <button type="button" className={primaryButton} disabled={busy || !correcting.notes.trim()}
                onClick={() => void saveCorrection()}>
                Save correction
              </button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}
