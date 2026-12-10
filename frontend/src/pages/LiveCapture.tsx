import { useEffect, useRef, useState } from 'react'
import type { Navigate } from '../App'
import { ApiView, Card, Field, Notice, PageHeader, Stat, inputClass, primaryButton, secondaryButton } from '../components/ui/kit'
import { errorMessage, useApi } from '../hooks/useApi'
import { api } from '../services/endpoints'
import type { CaptureJobStatus, CaptureSession, CaptureState } from '../services/types'

// The permit token is returned only once, when the session starts. It is kept for this
// browser tab only, so a capture can be run (or re-run) during the session.
const permitKey = (sessionId: string) => `rit-sync-vision.permit.${sessionId}`
const FINAL: CaptureState[] = ['COMPLETED', 'STOPPED', 'FAILED']
const steps: { state: CaptureState; label: string }[] = [
  { state: 'INITIALIZING', label: 'Checking permit and camera' },
  { state: 'CAPTURING', label: 'Detecting and tracking faces' },
  { state: 'PROCESSING', label: 'Matching identities' },
  { state: 'COMPLETED', label: 'Candidates ready for review' },
]
const order: CaptureState[] = ['QUEUED', 'INITIALIZING', 'CAPTURING', 'PROCESSING', 'COMPLETED']

export default function LiveCapture({ navigate }: { navigate: Navigate }) {
  const setup = useApi(async () => {
    const [classrooms, subjects, sessions] = await Promise.all([api.classrooms.list(), api.subjects.list(), api.sessions.list()])
    return { classrooms, subjects, sessions }
  })
  const [classroomId, setClassroomId] = useState('')
  const [subjectId, setSubjectId] = useState('')
  const [session, setSession] = useState<CaptureSession | null>(null)
  const [source, setSource] = useState('')
  const [customSource, setCustomSource] = useState('')
  const [duration, setDuration] = useState(30)
  const [job, setJob] = useState<CaptureJobStatus | null>(null)
  const [notice, setNotice] = useState<{ tone: 'good' | 'bad'; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const poll = useRef<number | null>(null)

  const permit = session ? sessionStorage.getItem(permitKey(session.session_id)) : null
  const resumable = (setup.data?.sessions ?? []).filter(
    (s) => s.status === 'ACTIVE' && sessionStorage.getItem(permitKey(s.session_id)),
  )

  useEffect(() => () => {
    if (poll.current) window.clearInterval(poll.current)
  }, [])

  function startPolling(sessionId: string) {
    if (poll.current) window.clearInterval(poll.current)
    poll.current = window.setInterval(async () => {
      try {
        const s = await api.capture.status(sessionId)
        setJob(s)
        if (FINAL.includes(s.state) && poll.current) {
          window.clearInterval(poll.current)
          poll.current = null
        }
      } catch {
        // keep polling; a transient network error should not end the view
      }
    }, 1000)
  }

  async function startSession() {
    setBusy(true)
    setNotice(null)
    try {
      const s = await api.sessions.start(Number(classroomId), Number(subjectId))
      if (s.active_permit?.permit_token) sessionStorage.setItem(permitKey(s.session_id), s.active_permit.permit_token)
      setSession(s)
      setJob(null)
      setNotice({ tone: 'good', text: `Session ${s.session_id} started. You can now run the AI capture.` })
      setup.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    } finally {
      setBusy(false)
    }
  }

  async function startCapture() {
    if (!session || !permit) return
    setBusy(true)
    setNotice(null)
    try {
      const camera = source === 'custom' ? customSource.trim() : source
      const s = await api.capture.start(session.session_id, {
        permit_token: permit,
        duration_seconds: duration,
        ...(camera ? { camera_source: camera } : {}),
      })
      setJob(s)
      startPolling(session.session_id)
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    } finally {
      setBusy(false)
    }
  }

  async function stopCapture() {
    if (!session) return
    try {
      setJob(await api.capture.stop(session.session_id))
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    }
  }

  async function endSession() {
    if (!session || !window.confirm('Complete this session? No further captures can run in it.')) return
    try {
      await api.sessions.complete(session.session_id)
      sessionStorage.removeItem(permitKey(session.session_id))
      setNotice({ tone: 'good', text: 'Session completed.' })
      setSession(null)
      setJob(null)
      setup.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    }
  }

  const running = job !== null && !FINAL.includes(job.state)
  const reached = (state: CaptureState) =>
    job !== null && (job.state === 'COMPLETED' || order.indexOf(job.state) >= order.indexOf(state))

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Classroom monitoring" title="Live Capture & AI Processing"
        subtitle="Start an authorized session, then run a bounded AI capture window" />
      {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}

      <ApiView loading={setup.loading && !setup.data} error={setup.error} onRetry={setup.reload}>
        {setup.data && !session && (
          <Card title="1. Start a session" subtitle="A session issues the capture permit the camera needs">
            <div className="flex flex-wrap items-end gap-4 p-5">
              <div className="min-w-56">
                <Field label="Classroom" htmlFor="cap-room">
                  <select id="cap-room" className={inputClass} value={classroomId} onChange={(e) => setClassroomId(e.target.value)}>
                    <option value="">Choose…</option>
                    {setup.data.classrooms.filter((c) => c.is_active).map((c) => (
                      <option key={c.id} value={c.id}>{c.room_number} · {c.name}</option>
                    ))}
                  </select>
                </Field>
              </div>
              <div className="min-w-56">
                <Field label="Subject" htmlFor="cap-subject">
                  <select id="cap-subject" className={inputClass} value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
                    <option value="">Choose…</option>
                    {setup.data.subjects.filter((s) => s.is_active).map((s) => (
                      <option key={s.id} value={s.id}>{s.subject_code} · {s.name}</option>
                    ))}
                  </select>
                </Field>
              </div>
              <button type="button" className={primaryButton} disabled={busy || !classroomId || !subjectId}
                onClick={() => void startSession()}>
                Start session
              </button>
            </div>
            {resumable.length > 0 && (
              <div className="border-t border-white/10 p-5 text-sm">
                <p className="mb-2 text-gray-400">Or continue an active session started in this tab:</p>
                <div className="flex flex-wrap gap-2">
                  {resumable.map((s) => (
                    <button key={s.session_id} type="button" className={secondaryButton} onClick={() => setSession(s)}>
                      {s.session_id}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </Card>
        )}

        {session && (
          <section className="grid gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(260px,1fr)]">
            <Card title={`2. Run the AI capture · ${session.session_id}`}
              subtitle="Frames are processed in memory and never stored">
              <div className="space-y-5 p-5">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Camera" htmlFor="cap-source">
                    <select id="cap-source" className={inputClass} value={source} disabled={running}
                      onChange={(e) => setSource(e.target.value)}>
                      <option value="">Classroom camera (default)</option>
                      <option value="0">This computer’s webcam (device 0)</option>
                      <option value="synthetic">Synthetic test feed</option>
                      <option value="custom">Other stream URL or video file…</option>
                    </select>
                  </Field>
                  <Field label="Capture window" htmlFor="cap-duration">
                    <select id="cap-duration" className={inputClass} value={duration} disabled={running}
                      onChange={(e) => setDuration(Number(e.target.value))}>
                      {[30, 60, 90, 120].map((d) => <option key={d} value={d}>{d} seconds</option>)}
                    </select>
                  </Field>
                </div>
                {source === 'custom' && (
                  <Field label="rtsp:// URL, csi://0, sim://?…, or a clip name in recordings/" htmlFor="cap-custom">
                    <input id="cap-custom" className={inputClass} value={customSource} disabled={running}
                      onChange={(e) => setCustomSource(e.target.value)} />
                  </Field>
                )}
                {!permit && (
                  <Notice tone="bad">The permit for this session is not available in this tab. Start a new session.</Notice>
                )}
                <div className="flex flex-wrap gap-3">
                  <button type="button" className={primaryButton} disabled={busy || running || !permit}
                    onClick={() => void startCapture()}>
                    {job ? 'Run capture again' : 'Start capture'}
                  </button>
                  <button type="button" className={secondaryButton} disabled={!running} onClick={() => void stopCapture()}>
                    Stop capture
                  </button>
                  <button type="button" className={secondaryButton} disabled={running}
                    onClick={() => navigate('Attendance Review', session.session_id)}>
                    Review attendance
                  </button>
                  <button type="button" className={secondaryButton} disabled={running} onClick={() => void endSession()}>
                    Complete session
                  </button>
                </div>
                {job?.error && <Notice tone="bad">{job.error}</Notice>}
                {job?.state === 'FAILED' && job.fault_reasons.length > 0 && (
                  <Notice tone="bad">Capture failed: {job.fault_reasons.join(', ')}</Notice>
                )}
              </div>
            </Card>

            <Card title="Processing status" subtitle={job ? `State: ${job.state}` : 'Waiting to start'}>
              <ul className="space-y-4 p-5">
                {steps.map((step) => (
                  <li key={step.state} className="flex items-center justify-between gap-3">
                    <span className="text-sm text-gray-300">{step.label}</span>
                    <span className={`rounded-full px-3 py-1 text-xs ${
                      job?.state === step.state && running ? 'bg-amber-400/10 text-amber-300'
                        : reached(step.state) ? 'bg-emerald-500/15 text-emerald-200' : 'bg-white/5 text-gray-400'
                    }`}>
                      {job?.state === step.state && running ? 'In progress' : reached(step.state) ? 'Done' : 'Waiting'}
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          </section>
        )}

        {job && FINAL.includes(job.state) && (
          <div className="grid gap-4 sm:grid-cols-4">
            <Stat label="Frames processed" value={job.frames_processed ?? '—'} />
            <Stat label="Present candidates" value={job.stored.present_candidates ?? 0} tone="good" />
            <Stat label="Needs review" value={job.stored.needs_review ?? 0} tone="warn" />
            <Stat label="Not observed" value={job.stored.not_observed ?? 0} tone="muted" />
          </div>
        )}
      </ApiView>

      <p className="text-sm text-gray-500">
        The AI only proposes. Every record is reviewed and finalized by the teacher; “not observed” never means absent.
      </p>
    </div>
  )
}
