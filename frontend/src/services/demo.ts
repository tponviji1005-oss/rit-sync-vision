// Laptop camera demo: REST calls and the live stream (browser camera frames out, live view in).
import { ApiError, request, tokenStore } from './api'
import type { CaptureJobStatus } from './types'

const enc = encodeURIComponent

export type DemoPerson = { student_id: string; name: string; is_enrolled: boolean }

export type LiveLabel = {
  state: 'MATCHED' | 'UNKNOWN' | 'NEEDS_REVIEW' | 'INSUFFICIENT_QUALITY'
  student_id: string | null
  student_name: string | null
  confidence: number
  evidence_frames: number
  enough_evidence: boolean
}

export type LiveFace = {
  track_id: string
  bbox: { x: number; y: number; width: number; height: number; confidence: number }
  usable: boolean
  face_size_pixels: number
  quality_score: number
  quality_reasons: string[]
  label: LiveLabel
}

export type LiveStats = {
  session_id: string
  frames_processed: number
  faces_in_frame: number
  max_faces_in_frame: number
  face_observations: number
  usable_observations: number
  tracks: number
  recognized_students: number
  unknown_tracks: number
  needs_review_tracks: number
  quality_rejections: Record<string, number>
  recognized: { student_id: string; student_name: string | null; first_seen_ms: number; frames_seen: number; best_confidence: number }[]
  frames_per_second: number
  avg_frame_ms: number
  elapsed_ms: number
  frame_width: number | null
  frame_height: number | null
}

export type LiveFrame = {
  frame_index: number
  frame_width: number
  frame_height: number
  elapsed_ms: number
  frame_processing_ms: number
  faces: LiveFace[]
  active_tracks: number
  total_tracks: number
}

export type DemoStatus = {
  enabled: boolean
  is_demo_user: boolean
  classroom: { id: number; room_number: string; name: string }
  subject: { id: number; subject_code: string; name: string }
  roster: DemoPerson[]
  active_run: { session_id: string; capture: CaptureJobStatus | null; stats: LiveStats } | null
}

export type DemoRun = {
  session_id: string
  permit_token: string
  stream_id: string
  duration_seconds: number
}

export const demoApi = {
  status: () => request<DemoStatus>('/api/v1/demo/status'),
  addPerson: (first_name: string, last_name: string) =>
    request<DemoPerson>('/api/v1/demo/students', { method: 'POST', body: { first_name, last_name } }),
  enroll: (studentId: string, snapshots: Blob[], consent: boolean) => {
    const form = new FormData()
    snapshots.forEach((b, i) => form.append('images', b, `snapshot-${i + 1}.jpg`))
    form.append('consent', consent ? 'true' : 'false')
    return request<{ is_enrolled: boolean; message?: string }>(`/api/v1/demo/students/${enc(studentId)}/face`, {
      method: 'POST',
      form,
    })
  },
  removePerson: (studentId: string) =>
    request<void>(`/api/v1/demo/students/${enc(studentId)}`, { method: 'DELETE' }),
  startRun: (duration_seconds: number) =>
    request<DemoRun>('/api/v1/demo/runs', { method: 'POST', body: { duration_seconds } }),
  runStatus: (sessionId: string) =>
    request<{ session_id: string; capture: CaptureJobStatus | null; stats: LiveStats }>(
      `/api/v1/demo/runs/${enc(sessionId)}`,
    ),
  stopRun: (sessionId: string) =>
    request<CaptureJobStatus>(`/api/v1/demo/runs/${enc(sessionId)}/stop`, { method: 'POST' }),
}

/** Is the signed-in account the demo account? false when the demo is off or for anyone else. */
export async function isDemoAccount(): Promise<boolean> {
  try {
    return (await demoApi.status()).is_demo_user
  } catch (err) {
    if (err instanceof ApiError && (err.status === 404 || err.status === 403)) return false
    throw err
  }
}

/** Grab the current video frame as a JPEG, scaled so its width is at most maxWidth. */
export function snapshot(video: HTMLVideoElement, maxWidth: number, quality = 0.85): Promise<Blob | null> {
  const w = video.videoWidth
  const h = video.videoHeight
  if (!w || !h) return Promise.resolve(null)
  const scale = Math.min(1, maxWidth / w)
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(w * scale)
  canvas.height = Math.round(h * scale)
  const ctx = canvas.getContext('2d')
  if (!ctx) return Promise.resolve(null)
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
  return new Promise((resolve) => canvas.toBlob((b) => resolve(b), 'image/jpeg', quality))
}

export type StreamEvents = {
  onReady?: () => void
  onFrame?: (frame: LiveFrame, stats?: LiveStats) => void
  onState?: (capture: CaptureJobStatus) => void
  onDone?: (capture: CaptureJobStatus, stats: LiveStats) => void
  onError?: (message: string) => void
  onClose?: () => void
}

function streamUrl(sessionId: string): string {
  const base = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''
  const origin = base ? new URL(base, window.location.href) : new URL(window.location.href)
  const proto = origin.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${origin.host}/api/v1/demo/runs/${enc(sessionId)}/stream`
}

/**
 * One live demo run: sends camera frames from `video` (about `fps` per second, never queuing
 * more than one) and reports the live view. Frames are encoded in the browser and sent once;
 * the server keeps none of them.
 */
export class DemoStream {
  private ws: WebSocket | null = null
  private timer: number | null = null
  private sending = false
  private finished = false
  private video: HTMLVideoElement
  private run: DemoRun
  private events: StreamEvents
  private fps: number
  private frameWidth: number

  constructor(video: HTMLVideoElement, run: DemoRun, events: StreamEvents, fps = 8, frameWidth = 640) {
    this.video = video
    this.run = run
    this.events = events
    this.fps = fps
    this.frameWidth = frameWidth
  }

  start(): void {
    const ws = new WebSocket(streamUrl(this.run.session_id))
    ws.binaryType = 'arraybuffer'
    this.ws = ws
    ws.onopen = () => {
      ws.send(JSON.stringify({ type: 'start', token: tokenStore.get(), permit_token: this.run.permit_token }))
    }
    ws.onmessage = (ev) => {
      if (typeof ev.data !== 'string') return
      let msg: Record<string, unknown>
      try {
        msg = JSON.parse(ev.data)
      } catch {
        return
      }
      switch (msg.type) {
        case 'ready':
          this.events.onReady?.()
          this.startSending()
          break
        case 'frame':
          this.events.onFrame?.(msg as unknown as LiveFrame, msg.stats as LiveStats | undefined)
          break
        case 'state':
          this.events.onState?.(msg.capture as CaptureJobStatus)
          break
        case 'done':
          this.finished = true
          this.stopSending()
          this.events.onDone?.(msg.capture as CaptureJobStatus, msg.stats as LiveStats)
          break
        case 'error':
          this.events.onError?.(String(msg.detail ?? 'The live stream was refused'))
          break
      }
    }
    ws.onerror = () => {
      if (!this.finished) this.events.onError?.('The live connection to the server failed')
    }
    ws.onclose = () => {
      this.stopSending()
      this.events.onClose?.()
    }
  }

  /** Presenter stop: the capture ends early and its candidates still go to review. */
  requestStop(): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: 'stop' }))
  }

  /** Leave the page or switch the camera off: closes the stream (a mid-run close is a camera fault). */
  close(): void {
    this.stopSending()
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) this.ws.close()
    this.ws = null
  }

  private startSending(): void {
    this.stopSending()
    this.timer = window.setInterval(() => void this.sendFrame(), Math.round(1000 / this.fps))
  }

  private stopSending(): void {
    if (this.timer !== null) window.clearInterval(this.timer)
    this.timer = null
  }

  private async sendFrame(): Promise<void> {
    const ws = this.ws
    if (!ws || ws.readyState !== WebSocket.OPEN || this.sending || ws.bufferedAmount > 0) return
    this.sending = true
    try {
      const blob = await snapshot(this.video, this.frameWidth, 0.8)
      if (blob && ws.readyState === WebSocket.OPEN) ws.send(await blob.arrayBuffer())
    } finally {
      this.sending = false
    }
  }
}
