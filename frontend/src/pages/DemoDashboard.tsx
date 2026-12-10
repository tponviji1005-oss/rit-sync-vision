import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiView, Card, Field, Notice, StatusBadge, inputClass, primaryButton, secondaryButton, smallButton } from '../components/ui/kit'
import { errorMessage, useApi } from '../hooks/useApi'
import { DemoStream, demoApi, snapshot } from '../services/demo'
import type { DemoRun, LiveFace, LiveFrame, LiveStats } from '../services/demo'
import { api } from '../services/endpoints'
import type { CaptureJobStatus, SessionAttendanceSummary } from '../services/types'

type Phase = 'idle' | 'connecting' | 'live' | 'done'

const REASONS: Record<string, string> = {
  FACE_TOO_SMALL: 'Too small or far',
  IMAGE_BLUR: 'Blurred',
  POOR_LIGHTING: 'Poor lighting',
  FACE_OCCLUDED: 'Covered',
  FACE_ANGLE_UNSUITABLE: 'Turned away',
  INSUFFICIENT_QUALITY: 'Low quality',
}
const FAULTS: Record<string, string> = {
  CAMERA_DISCONNECTED: 'The camera stopped sending frames',
  CAMERA_FROZEN: 'The camera picture froze',
  CAPTURE_STOPPED_BY_TEACHER: 'Stopped by the presenter',
  MODEL_VERSION_MISMATCH: 'Some enrollments were made with another model version',
}

function faceStyle(face: LiveFace): { color: string; text: string } {
  const l = face.label
  if (!face.usable && l.state === 'INSUFFICIENT_QUALITY') {
    return { color: '#ef4444', text: face.quality_reasons.map((r) => REASONS[r] ?? r).join(', ') || 'Low quality' }
  }
  if (l.state === 'MATCHED' && l.enough_evidence) {
    return { color: '#22c55e', text: `${l.student_name ?? l.student_id} · ${Math.round(l.confidence * 100)}%` }
  }
  if (l.state === 'MATCHED') return { color: '#38bdf8', text: `Checking… (${l.evidence_frames} frames)` }
  if (l.state === 'NEEDS_REVIEW') return { color: '#f59e0b', text: 'Needs review' }
  if (l.state === 'UNKNOWN') return { color: '#a1a1aa', text: l.enough_evidence ? 'Unknown person' : 'Checking…' }
  return { color: '#ef4444', text: 'Low quality' }
}

/** Draw the live boxes over the video, matching how the video is fitted in its element. */
function drawOverlay(canvas: HTMLCanvasElement, video: HTMLVideoElement, frame: LiveFrame | null) {
  const cw = video.clientWidth
  const ch = video.clientHeight
  const dpr = window.devicePixelRatio || 1
  canvas.width = Math.round(cw * dpr)
  canvas.height = Math.round(ch * dpr)
  canvas.style.width = `${cw}px`
  canvas.style.height = `${ch}px`
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, cw, ch)
  if (!frame || !frame.frame_width || !frame.frame_height) return
  const scale = Math.min(cw / frame.frame_width, ch / frame.frame_height)
  const ox = (cw - frame.frame_width * scale) / 2
  const oy = (ch - frame.frame_height * scale) / 2
  ctx.font = '600 14px system-ui, sans-serif'
  for (const face of frame.faces) {
    const { color, text } = faceStyle(face)
    const x = ox + face.bbox.x * scale
    const y = oy + face.bbox.y * scale
    const w = face.bbox.width * scale
    const h = face.bbox.height * scale
    ctx.strokeStyle = color
    ctx.lineWidth = 3
    ctx.strokeRect(x, y, w, h)
    const tw = ctx.measureText(text).width + 12
    const ty = y > 26 ? y - 24 : y + h
    ctx.fillStyle = color
    ctx.fillRect(x - 1.5, ty, tw, 22)
    ctx.fillStyle = '#0d0d0f'
    ctx.fillText(text, x + 5, ty + 16)
  }
}

function Counter({ label, value, tone = 'default' }: { label: string; value: string | number; tone?: 'default' | 'good' | 'warn' | 'bad' }) {
  const tones = {
    default: 'border-white/10 bg-[#18181b]',
    good: 'border-emerald-500/30 bg-emerald-500/10',
    warn: 'border-amber-500/30 bg-amber-500/10',
    bad: 'border-red-500/30 bg-red-500/10',
  }
  return (
    <div className={`rounded-xl border p-4 ${tones[tone]}`}>
      <p className="text-xs text-gray-400">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
    </div>
  )
}

export default function DemoDashboard() {
  const status = useApi(() => demoApi.status())
  const videoRef = useRef<HTMLVideoElement>(null)
  const overlayRef = useRef<HTMLCanvasElement>(null)
  const mediaRef = useRef<MediaStream | null>(null)
  const liveRef = useRef<DemoStream | null>(null)
  const doneRef = useRef(false)

  const [cameraOn, setCameraOn] = useState(false)
  const [cameraError, setCameraError] = useState<string | null>(null)
  const [duration, setDuration] = useState(30)
  const [phase, setPhase] = useState<Phase>('idle')
  const [run, setRun] = useState<DemoRun | null>(null)
  const [capture, setCapture] = useState<CaptureJobStatus | null>(null)
  const [frame, setFrame] = useState<LiveFrame | null>(null)
  const [stats, setStats] = useState<LiveStats | null>(null)
  const [notice, setNotice] = useState<{ tone: 'good' | 'bad' | 'info'; text: string } | null>(null)

  const [review, setReview] = useState<SessionAttendanceSummary | null>(null)
  const [decisions, setDecisions] = useState<Record<string, 'PRESENT' | 'ABSENT' | ''>>({})
  const [finalizing, setFinalizing] = useState(false)

  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [consent, setConsent] = useState(false)
  const [enrolling, setEnrolling] = useState<string | null>(null)

  const roster = status.data?.roster ?? []
  const names = Object.fromEntries(roster.map((p) => [p.student_id, p.name]))

  // ------------------------------------------------------------ camera
  const stopCamera = useCallback(() => {
    mediaRef.current?.getTracks().forEach((t) => t.stop())
    mediaRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
    setCameraOn(false)
  }, [])

  async function startCamera() {
    setCameraError(null)
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      setCameraError('The browser only allows the camera on localhost or https. Open the demo at http://localhost:5173.')
      return
    }
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' },
        audio: false,
      })
      mediaRef.current = media
      const video = videoRef.current
      if (video) {
        video.srcObject = media
        await video.play()
      }
      setCameraOn(true)
    } catch (err) {
      const name = err instanceof DOMException ? err.name : ''
      setCameraError(
        name === 'NotAllowedError'
          ? 'Camera permission was refused. Allow the camera for this site in the browser, then try again.'
          : name === 'NotFoundError'
            ? 'No camera was found on this computer.'
            : name === 'NotReadableError'
              ? 'The camera is in use by another app. Close it and try again.'
              : 'The camera could not be started.',
      )
    }
  }

  useEffect(() => () => {
    liveRef.current?.close()
    mediaRef.current?.getTracks().forEach((t) => t.stop())
  }, [])

  // ------------------------------------------------------------ overlay
  useEffect(() => {
    const canvas = overlayRef.current
    const video = videoRef.current
    if (!canvas || !video) return
    drawOverlay(canvas, video, phase === 'live' ? frame : null)
  }, [frame, phase])

  useEffect(() => {
    const onResize = () => {
      if (overlayRef.current && videoRef.current) drawOverlay(overlayRef.current, videoRef.current, null)
    }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  // ------------------------------------------------------------ run
  async function loadReview(sessionId: string) {
    try {
      const summary = await api.attendance.session(sessionId)
      setReview(summary)
      setDecisions(
        Object.fromEntries(
          summary.records
            .filter((r) => !r.is_finalized)
            .map((r) => [r.student_institutional_id, r.status === 'PRESENT_CANDIDATE' ? 'PRESENT' : '']),
        ),
      )
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    }
  }

  // The live connection closed before the run finished (network, server restart, refused start):
  // the capture still ends on the server (as a camera fault if it had started), so show its result.
  async function recoverAfterClose(sessionId: string) {
    for (let i = 0; i < 40; i++) {
      try {
        const s = await demoApi.runStatus(sessionId)
        if (!s.capture) break
        if (['COMPLETED', 'STOPPED', 'FAILED'].includes(s.capture.state)) {
          setCapture(s.capture)
          setStats(s.stats)
          setPhase('done')
          void loadReview(sessionId)
          status.reload()
          return
        }
      } catch {
        break
      }
      await new Promise((resolve) => setTimeout(resolve, 1000))
    }
    setPhase('idle')
  }

  async function startRun() {
    const video = videoRef.current
    if (!video || !cameraOn) return
    setNotice(null)
    setReview(null)
    setFrame(null)
    setStats(null)
    setCapture(null)
    doneRef.current = false
    setPhase('connecting')
    try {
      const r = await demoApi.startRun(duration)
      setRun(r)
      const live = new DemoStream(video, r, {
        onReady: () => setPhase('live'),
        onFrame: (f, s) => {
          setFrame(f)
          if (s) setStats(s)
        },
        onState: (c) => setCapture(c),
        onDone: (c, s) => {
          doneRef.current = true
          setCapture(c)
          setStats(s)
          setPhase('done')
          void loadReview(r.session_id)
          status.reload()
        },
        onError: (message) => setNotice({ tone: 'bad', text: message }),
        onClose: () => {
          liveRef.current = null
          if (!doneRef.current) void recoverAfterClose(r.session_id)
        },
      })
      liveRef.current = live
      live.start()
    } catch (err) {
      setPhase('idle')
      setNotice({ tone: 'bad', text: errorMessage(err) })
    }
  }

  function stopRun() {
    liveRef.current?.requestStop()
  }

  async function finalize() {
    if (!run) return
    const chosen = Object.entries(decisions)
      .filter(([, v]) => v)
      .map(([student_id, v]) => ({ student_id, status: v as 'PRESENT' | 'ABSENT' }))
    if (!chosen.length) return
    setFinalizing(true)
    try {
      await api.attendance.finalize(run.session_id, chosen)
      setNotice({ tone: 'good', text: `Finalized ${chosen.length} decision${chosen.length === 1 ? '' : 's'}.` })
      await loadReview(run.session_id)
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    } finally {
      setFinalizing(false)
    }
  }

  // ------------------------------------------------------------ quick enroll
  async function quickEnroll() {
    const video = videoRef.current
    if (!video || !cameraOn || !firstName.trim() || !consent) return
    setEnrolling('Adding person…')
    setNotice(null)
    try {
      const person = await demoApi.addPerson(firstName.trim(), lastName.trim())
      const shots: Blob[] = []
      for (let i = 0; i < 3; i++) {
        setEnrolling(`Taking snapshot ${i + 1} of 3… look at the camera`)
        await new Promise((r) => setTimeout(r, 700))
        const b = await snapshot(video, 1280, 0.92)
        if (b) shots.push(b)
      }
      setEnrolling('Enrolling…')
      try {
        await demoApi.enroll(person.student_id, shots, consent)
      } catch (err) {
        await demoApi.removePerson(person.student_id).catch(() => undefined)
        throw err
      }
      setNotice({ tone: 'good', text: `${person.name} is enrolled. Snapshots were used once and not stored.` })
      setFirstName('')
      setLastName('')
      setConsent(false)
      status.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: `Enrollment failed: ${errorMessage(err)}` })
    } finally {
      setEnrolling(null)
    }
  }

  async function removePerson(studentId: string) {
    try {
      await demoApi.removePerson(studentId)
      status.reload()
    } catch (err) {
      setNotice({ tone: 'bad', text: errorMessage(err) })
    }
  }

  // ------------------------------------------------------------ view
  const running = phase === 'connecting' || phase === 'live'
  const elapsed = stats ? stats.elapsed_ms / 1000 : 0
  const progress = running && run ? Math.min(100, (elapsed / run.duration_seconds) * 100) : phase === 'done' ? 100 : 0
  const rejections = stats ? Object.entries(stats.quality_rejections).sort((a, b) => b[1] - a[1]) : []
  const maxRejection = Math.max(1, ...rejections.map(([, n]) => n))
  const totalRejections = rejections.reduce((sum, [, n]) => sum + n, 0)
  const pending = review?.records.filter((r) => !r.is_finalized) ?? []

  return (
    <ApiView loading={status.loading && !status.data} error={status.error} onRetry={status.reload}>
      <div className="space-y-6">
        {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}

        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
          {/* Camera and live view */}
          <Card
            title="Live camera"
            subtitle="Frames are analyzed in memory and never stored. Boxes show what the AI sees right now."
            actions={
              <div className="flex flex-wrap items-center gap-2">
                <select aria-label="Capture window" className={`${inputClass} w-auto`} value={duration}
                  disabled={running} onChange={(e) => setDuration(Number(e.target.value))}>
                  {[30, 60, 90, 120].map((d) => <option key={d} value={d}>{d} second window</option>)}
                </select>
                {!cameraOn ? (
                  <button type="button" className={primaryButton} onClick={startCamera}>Turn on camera</button>
                ) : running ? (
                  <button type="button" className={secondaryButton} onClick={stopRun} disabled={phase !== 'live'}>Stop early</button>
                ) : (
                  <>
                    <button type="button" className={primaryButton} onClick={startRun}>Start capture</button>
                    <button type="button" className={secondaryButton} onClick={stopCamera}>Camera off</button>
                  </>
                )}
              </div>
            }
          >
            <div className="relative aspect-video w-full bg-black">
              <video ref={videoRef} className="h-full w-full object-contain" muted playsInline aria-label="Camera preview" />
              <canvas ref={overlayRef} className="pointer-events-none absolute left-0 top-0" aria-hidden="true" />
              {!cameraOn && (
                <div className="absolute inset-0 grid place-items-center p-6 text-center text-gray-400">
                  <div>
                    <p className="text-lg text-white">Camera is off</p>
                    <p className="mt-1 text-sm">Turn on the camera to enroll people and run a capture.</p>
                    {cameraError && <p className="mt-3 text-sm text-red-300">{cameraError}</p>}
                  </div>
                </div>
              )}
              {running && (
                <span className="absolute right-3 top-3 flex items-center gap-2 rounded-full bg-[#cd202c] px-3 py-1 text-xs font-semibold">
                  <span className="h-2 w-2 animate-pulse rounded-full bg-white" /> {phase === 'live' ? 'Capturing' : 'Connecting'}
                </span>
              )}
            </div>
            <div className="h-1.5 w-full bg-white/5">
              <div className="h-full bg-[#cd202c] transition-all" style={{ width: `${progress}%` }} />
            </div>
            <div className="flex flex-wrap gap-4 p-4 text-xs text-gray-400">
              <span><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#22c55e]" /> Recognized</span>
              <span><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#38bdf8]" /> Collecting evidence</span>
              <span><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#f59e0b]" /> Needs review</span>
              <span><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#a1a1aa]" /> Unknown</span>
              <span><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#ef4444]" /> Rejected by quality gate</span>
              {running && run && <span className="ml-auto tabular-nums">{elapsed.toFixed(0)} / {run.duration_seconds} s</span>}
            </div>
          </Card>

          {/* Live statistics */}
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <Counter label="Faces in frame" value={frame && phase === 'live' ? frame.faces.length : stats?.faces_in_frame ?? 0} />
              <Counter label="Recognized" value={stats?.recognized_students ?? 0} tone="good" />
              <Counter label="Unknown people" value={stats?.unknown_tracks ?? 0} />
              <Counter label="Needs review" value={stats?.needs_review_tracks ?? 0} tone="warn" />
              <Counter label="Quality rejections" value={totalRejections} tone={totalRejections ? 'bad' : 'default'} />
              <Counter label="Tracks" value={stats?.tracks ?? 0} />
              <Counter label="Frames per second" value={stats ? stats.frames_per_second.toFixed(1) : '0.0'} />
              <Counter label="ms per frame" value={stats ? stats.avg_frame_ms.toFixed(0) : '0'} />
            </div>

            <Card title="Quality gate" subtitle="Faces set aside instead of guessed">
              <div className="space-y-2 p-4">
                {rejections.length === 0 && <p className="text-sm text-gray-400">No faces rejected yet.</p>}
                {rejections.map(([reason, n]) => (
                  <div key={reason}>
                    <div className="flex justify-between text-xs text-gray-300"><span>{REASONS[reason] ?? reason}</span><span className="tabular-nums">{n}</span></div>
                    <div className="mt-1 h-2 rounded bg-white/5"><div className="h-2 rounded bg-red-500/70" style={{ width: `${(n / maxRejection) * 100}%` }} /></div>
                  </div>
                ))}
              </div>
            </Card>

            <Card title="Recognized now" subtitle="Confirmed once enough frames agree">
              <ul className="divide-y divide-white/5">
                {(stats?.recognized ?? []).length === 0 && <li className="p-4 text-sm text-gray-400">Nobody recognized yet.</li>}
                {(stats?.recognized ?? []).map((r) => (
                  <li key={r.student_id} className="flex items-center justify-between gap-3 p-4 text-sm">
                    <div>
                      <p className="font-medium">{r.student_name ?? names[r.student_id] ?? r.student_id}</p>
                      <p className="text-xs text-gray-400">first seen at {(r.first_seen_ms / 1000).toFixed(1)} s · {r.frames_seen} frames</p>
                    </div>
                    <span className="rounded-full bg-emerald-500/15 px-3 py-1 text-xs text-emerald-200">{Math.round(r.best_confidence * 100)}%</span>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        </div>

        {/* Run summary and review */}
        {phase === 'done' && capture && (
          <div className="grid gap-6 xl:grid-cols-2">
            <Card title="Run summary" subtitle={`Session ${capture.session_id}`}>
              <div className="space-y-4 p-5 text-sm">
                <div className="grid grid-cols-3 gap-3">
                  <Counter label="Present candidates" value={capture.stored.present_candidates ?? 0} tone="good" />
                  <Counter label="Needs review" value={capture.stored.needs_review ?? 0} tone="warn" />
                  <Counter label="Not observed" value={review?.not_observed ?? capture.stored.not_observed ?? 0} />
                </div>
                <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-gray-300">
                  <dt className="text-gray-400">Result</dt><dd>{capture.state}</dd>
                  <dt className="text-gray-400">Frames analyzed</dt><dd>{capture.frames_processed ?? 0}</dd>
                  <dt className="text-gray-400">Faces tracked</dt><dd>{capture.tracks_detected ?? 0}</dd>
                  <dt className="text-gray-400">Processing time</dt><dd>{capture.processing_time_ms ? `${(capture.processing_time_ms / 1000).toFixed(1)} s` : '-'}</dd>
                  <dt className="text-gray-400">Models</dt><dd className="break-all">{capture.model_version ?? '-'}</dd>
                </dl>
                {capture.fault_reasons.length > 0 && (
                  <Notice tone={capture.state === 'FAILED' ? 'bad' : 'info'}>
                    {capture.fault_reasons.map((f) => FAULTS[f] ?? f).join('. ')}.
                    {capture.state === 'FAILED' && ' Every candidate was moved to Needs review.'}
                  </Notice>
                )}
                {capture.error && <Notice tone="bad">{capture.error}</Notice>}
                <p className="text-xs text-gray-400">The AI only proposes. Nobody is marked absent until the presenter decides below.</p>
              </div>
            </Card>

            <Card title="Review and finalize" subtitle="Decide each person, exactly as a teacher does"
              actions={<button type="button" className={primaryButton} onClick={finalize}
                disabled={finalizing || !Object.values(decisions).some(Boolean)}>{finalizing ? 'Finalizing…' : 'Finalize'}</button>}>
              <ul className="divide-y divide-white/5">
                {review === null && <li className="p-4 text-sm text-gray-400">Loading proposals…</li>}
                {review?.records.map((r) => (
                  <li key={r.student_institutional_id} className="flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
                    <div className="flex items-center gap-3">
                      <span className="font-medium">{names[r.student_institutional_id] ?? r.student_institutional_id}</span>
                      <StatusBadge status={r.status} />
                      {r.confidence != null && <span className="text-xs text-gray-400">{Math.round(r.confidence * 100)}%</span>}
                    </div>
                    {!r.is_finalized && (
                      <select aria-label={`Decision for ${names[r.student_institutional_id] ?? r.student_institutional_id}`}
                        className={`${inputClass} w-auto`} value={decisions[r.student_institutional_id] ?? ''}
                        onChange={(e) => setDecisions((d) => ({ ...d, [r.student_institutional_id]: e.target.value as 'PRESENT' | 'ABSENT' | '' }))}>
                        <option value="">Decide later</option>
                        <option value="PRESENT">Present</option>
                        <option value="ABSENT">Absent</option>
                      </select>
                    )}
                  </li>
                ))}
                {review && pending.length === 0 && <li className="p-4 text-sm text-emerald-200">Every decision is final.</li>}
              </ul>
            </Card>
          </div>
        )}

        {/* Demo roster and quick enroll */}
        <Card title="Demo people" subtitle="Enrolled from the webcam with consent. Kept apart from real classes.">
          <div className="grid gap-6 p-5 lg:grid-cols-2">
            <ul className="divide-y divide-white/5 rounded-lg border border-white/10">
              {roster.length === 0 && <li className="p-4 text-sm text-gray-400">No demo people yet. Enroll someone to see recognition.</li>}
              {roster.map((p) => (
                <li key={p.student_id} className="flex items-center justify-between gap-3 p-3 text-sm">
                  <div>
                    <p className="font-medium">{p.name}</p>
                    <p className="text-xs text-gray-400">{p.student_id} · {p.is_enrolled ? 'face enrolled' : 'not enrolled'}</p>
                  </div>
                  <button type="button" className={smallButton} disabled={running} onClick={() => removePerson(p.student_id)}>Remove</button>
                </li>
              ))}
            </ul>
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void quickEnroll() }}>
              <div className="grid grid-cols-2 gap-3">
                <Field label="First name" htmlFor="demo-first"><input id="demo-first" className={inputClass} value={firstName} onChange={(e) => setFirstName(e.target.value)} maxLength={100} /></Field>
                <Field label="Last name" htmlFor="demo-last"><input id="demo-last" className={inputClass} value={lastName} onChange={(e) => setLastName(e.target.value)} maxLength={100} /></Field>
              </div>
              <label className="flex items-start gap-2 text-sm text-gray-300">
                <input type="checkbox" className="mt-1" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                This person agrees to have their face enrolled for this demo. They can be removed at any time.
              </label>
              <button type="submit" className={primaryButton} disabled={!cameraOn || running || !firstName.trim() || !consent || enrolling !== null}>
                {enrolling ?? 'Take 3 snapshots and enroll'}
              </button>
              {!cameraOn && <p className="text-xs text-gray-400">Turn on the camera first.</p>}
            </form>
          </div>
        </Card>
      </div>
    </ApiView>
  )
}
