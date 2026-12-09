// Response and request types, mirroring the FastAPI schemas in backend/app/modules/*/schemas.py.

export type Role = 'admin' | 'teacher'

export type User = {
  id: number
  email: string
  username: string
  full_name: string
  role: Role
  is_active: boolean
  created_at: string
  updated_at: string
}

export type Student = {
  id: number
  student_id: string
  first_name: string
  last_name: string
  email: string | null
  is_active: boolean
  is_enrolled: boolean
  created_at: string
  updated_at: string
}

export type Classroom = {
  id: number
  room_number: string
  name: string
  capacity: number | null
  camera_stream_url: string | null
  is_active: boolean
  created_at: string
  updated_at: string
}

export type Subject = {
  id: number
  subject_code: string
  name: string
  department: string | null
  description: string | null
  is_active: boolean
  created_at: string
  updated_at: string
}

export type Permit = {
  permit_id: string
  permit_token: string | null
  classroom_id: number
  camera_stream_url: string | null
  issued_at: string
  expires_at: string
  is_valid: boolean
}

export type CaptureSession = {
  id: number
  session_id: string
  classroom_id: number
  subject_id: number
  teacher_id: number
  status: 'ACTIVE' | 'COMPLETED' | 'CANCELLED' | 'EXPIRED' | string
  camera_stream_url: string | null
  start_time: string
  end_time: string | null
  expires_at: string
  created_at: string
  updated_at: string
  active_permit: Permit | null
}

// The meanings come from MANAGE.md: only PRESENT and ABSENT are teacher decisions,
// and NOT_OBSERVED never means ABSENT.
export type AttendanceStatus = 'PRESENT_CANDIDATE' | 'NEEDS_REVIEW' | 'NOT_OBSERVED' | 'PRESENT' | 'ABSENT'

export type AttendanceRecord = {
  id: number
  session_id: number
  session_code: string | null
  student_id: number
  student_institutional_id: string
  status: AttendanceStatus
  is_finalized: boolean
  confidence: number | null
  source: string
  finalized_by_id: number | null
  finalized_at: string | null
  previous_status: string | null
  notes: string | null
  created_at: string
  updated_at: string
}

export type SessionAttendanceSummary = {
  session_id: number
  session_code: string | null
  total_enrolled: number
  present_candidates: number
  needs_review: number
  not_observed: number
  finalized_present: number
  finalized_absent: number
  records: AttendanceRecord[]
}

export type CaptureState = 'QUEUED' | 'INITIALIZING' | 'CAPTURING' | 'PROCESSING' | 'COMPLETED' | 'STOPPED' | 'FAILED'

export type CaptureJobStatus = {
  session_id: string
  state: CaptureState
  camera_kind: string
  duration_seconds: number
  started_at: string
  finished_at: string | null
  stop_requested: boolean
  frames_processed: number | null
  tracks_detected: number | null
  processing_time_ms: number | null
  model_version: string | null
  fault_reasons: string[]
  stored: Record<string, number>
  error: string | null
}

export type FaceStatus = {
  student_id: string
  is_enrolled: boolean
  model_version: string | null
  images_used: number | null
  enrolled_at: string | null
  message?: string
  rejected_reasons?: string[]
}

export type StudentReport = {
  student_id: string
  sessions_recorded: number
  finalized_present: number
  finalized_absent: number
  awaiting_teacher_review: number
  attendance_rate: number | null
  note: string
}

export type AuditEntry = {
  id: number
  actor_id: number | null
  action: string
  entity_type: string
  entity_id: string | null
  details: Record<string, unknown>
  created_at: string
}

export type AIStatus = {
  engine_package: string
  available: boolean
  status: string
  model_ready?: boolean
  detail: string
  components?: Record<string, string>
}

export type AIHealth = {
  camera_ready: boolean
  model_ready: boolean
  overall_status: string
  details: Record<string, unknown>
}
