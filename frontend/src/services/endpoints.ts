import { request } from './api'
import type {
  AIHealth,
  AIStatus,
  AttendanceRecord,
  AuditEntry,
  CaptureJobStatus,
  CaptureSession,
  Classroom,
  FaceStatus,
  SessionAttendanceSummary,
  Student,
  StudentReport,
  Subject,
  User,
} from './types'

const enc = encodeURIComponent

export const api = {
  login: (username: string, password: string) =>
    request<{ access_token: string; token_type: string }>('/api/v1/auth/login', {
      method: 'POST',
      body: { username, password },
    }),
  demoAvailable: () => request<{ enabled: boolean }>('/api/v1/auth/demo'),
  demoLogin: () =>
    request<{ access_token: string; token_type: string }>('/api/v1/auth/demo-login', { method: 'POST' }),
  me: () => request<User>('/api/v1/auth/me'),

  users: {
    list: () => request<User[]>('/api/v1/users/'),
    create: (body: { username: string; email: string; full_name: string; password: string; role: string }) =>
      request<User>('/api/v1/users/', { method: 'POST', body }),
  },

  students: {
    list: () => request<Student[]>('/api/v1/students/?limit=1000'),
    create: (body: Partial<Student>) => request<Student>('/api/v1/students/', { method: 'POST', body }),
    update: (id: string, body: Partial<Student>) =>
      request<Student>(`/api/v1/students/${enc(id)}`, { method: 'PUT', body }),
    remove: (id: string) => request<unknown>(`/api/v1/students/${enc(id)}`, { method: 'DELETE' }),
  },

  face: {
    status: (id: string) => request<FaceStatus>(`/api/v1/students/${enc(id)}/face`),
    enroll: (id: string, files: File[]) => {
      const form = new FormData()
      files.forEach((f) => form.append('images', f))
      return request<FaceStatus>(`/api/v1/students/${enc(id)}/face`, { method: 'POST', form })
    },
    revoke: (id: string) => request<FaceStatus>(`/api/v1/students/${enc(id)}/face`, { method: 'DELETE' }),
  },

  classrooms: {
    list: () => request<Classroom[]>('/api/v1/classrooms/?limit=500'),
    create: (body: Partial<Classroom>) => request<Classroom>('/api/v1/classrooms/', { method: 'POST', body }),
    update: (id: number, body: Partial<Classroom>) =>
      request<Classroom>(`/api/v1/classrooms/${id}`, { method: 'PUT', body }),
    remove: (id: number) => request<unknown>(`/api/v1/classrooms/${id}`, { method: 'DELETE' }),
  },

  subjects: {
    list: () => request<Subject[]>('/api/v1/subjects/?limit=500'),
    create: (body: Partial<Subject>) => request<Subject>('/api/v1/subjects/', { method: 'POST', body }),
    update: (id: number, body: Partial<Subject>) =>
      request<Subject>(`/api/v1/subjects/${id}`, { method: 'PUT', body }),
    remove: (id: number) => request<unknown>(`/api/v1/subjects/${id}`, { method: 'DELETE' }),
  },

  sessions: {
    list: () => request<CaptureSession[]>('/api/v1/sessions/?limit=200'),
    start: (classroom_id: number, subject_id: number, duration_minutes = 60) =>
      request<CaptureSession>('/api/v1/sessions/', {
        method: 'POST',
        body: { classroom_id, subject_id, duration_minutes },
      }),
    complete: (id: string) => request<CaptureSession>(`/api/v1/sessions/${enc(id)}/complete`, { method: 'POST' }),
    cancel: (id: string) => request<CaptureSession>(`/api/v1/sessions/${enc(id)}/cancel`, { method: 'POST' }),
  },

  capture: {
    start: (sessionId: string, body: { permit_token: string; camera_source?: string; duration_seconds: number }) =>
      request<CaptureJobStatus>(`/api/v1/sessions/${enc(sessionId)}/capture`, { method: 'POST', body }),
    status: (sessionId: string) => request<CaptureJobStatus>(`/api/v1/sessions/${enc(sessionId)}/capture`),
    stop: (sessionId: string) =>
      request<CaptureJobStatus>(`/api/v1/sessions/${enc(sessionId)}/capture/stop`, { method: 'POST' }),
  },

  attendance: {
    session: (sessionId: string) =>
      request<SessionAttendanceSummary>(`/api/v1/attendance/sessions/${enc(sessionId)}`),
    finalize: (sessionId: string, decisions: { student_id: string; status: 'PRESENT' | 'ABSENT'; notes?: string }[]) =>
      request<AttendanceRecord[]>(`/api/v1/attendance/sessions/${enc(sessionId)}/finalize`, {
        method: 'POST',
        body: { decisions },
      }),
    correct: (recordId: number, status: 'PRESENT' | 'ABSENT', notes: string) =>
      request<AttendanceRecord>(`/api/v1/attendance/records/${recordId}`, { method: 'PUT', body: { status, notes } }),
    studentHistory: (studentId: string) =>
      request<AttendanceRecord[]>(`/api/v1/attendance/students/${enc(studentId)}`),
  },

  reports: {
    sessionCsv: (sessionId: string) =>
      request<string>(`/api/v1/reports/sessions/${enc(sessionId)}/csv`, { raw: true }),
    student: (studentId: string) => request<StudentReport>(`/api/v1/reports/students/${enc(studentId)}`),
  },

  audit: { list: () => request<AuditEntry[]>('/api/v1/audit-logs/?limit=100') },

  system: {
    health: () => request<{ status: string; service: string; version?: string }>('/api/v1/health'),
    aiStatus: () => request<AIStatus>('/api/v1/attendance/ai-status'),
    aiHealth: () => request<AIHealth>('/api/v1/ai/health'),
    hardware: () =>
      request<{
        configured_source: string
        indicator: string
        device: { driver?: string; uri: string; healthy: boolean; status: string; resolution?: string; error?: string }
        drivers: Record<string, string>
      }>('/api/v1/ai/hardware'),
    edgeSync: () =>
      request<{
        run_mode: string
        device_id: string
        server_url: string | null
        counts: Record<string, number>
        needs_attention: { event_id: string; status: string; session_id: string; error: string | null }[]
        last_success: string | null
        last_error: string | null
      }>('/api/v1/edge/sync-status'),
    syncStatus: () => request<{ status: string; module: string; version: string }>('/api/v1/sync/status'),
  },
}
