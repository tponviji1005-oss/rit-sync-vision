import type { Navigate } from '../App'
import { useAuth } from '../auth/AuthContext'
import {
  ApiView, Card, PageHeader, Stat, smallButton,
} from '../components/ui/kit'
import { formatDateTime } from '../utils/format'
import { useApi } from '../hooks/useApi'
import { api } from '../services/endpoints'

export default function Dashboard({ navigate }: { navigate: Navigate }) {
  const { user } = useAuth()
  const state = useApi(async () => {
    const [students, sessions, classrooms, subjects, ai] = await Promise.all([
      api.students.list(),
      api.sessions.list(),
      api.classrooms.list(),
      api.subjects.list(),
      api.system.aiStatus().catch(() => null),
    ])
    return { students, sessions, classrooms, subjects, ai }
  })

  const d = state.data
  const today = new Date().toDateString()
  const roomName = (id: number) => d?.classrooms.find((c) => c.id === id)?.name ?? `Room ${id}`
  const subjectName = (id: number) => d?.subjects.find((s) => s.id === id)?.subject_code ?? `Subject ${id}`

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={user?.role === 'admin' ? 'Administrator workspace' : 'Teacher workspace'}
        title="Dashboard"
        subtitle={`Welcome, ${user?.full_name ?? ''}`}
      />

      <ApiView loading={state.loading && !d} error={state.error} onRetry={state.reload}>
        {d && (
          <>
            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <Stat label="Active students" value={d.students.filter((s) => s.is_active).length} />
              <Stat label="Face enrolled" value={d.students.filter((s) => s.is_enrolled).length} />
              <Stat
                label="Sessions today"
                value={d.sessions.filter((s) => new Date(s.start_time).toDateString() === today).length}
              />
              <Stat
                label="AI engine"
                value={<span className="text-xl">{d.ai?.status ?? 'Unavailable'}</span>}
                tone={d.ai?.status === 'HEALTHY' ? 'good' : 'warn'}
              />
            </section>

            <section className="grid gap-6 xl:grid-cols-[1.5fr_1fr]">
              <Card title="Recent sessions" subtitle="Your latest capture sessions">
                {d.sessions.length === 0 ? (
                  <p className="p-5 text-sm text-gray-400">No sessions yet. Start one from Live Capture.</p>
                ) : (
                  <div className="divide-y divide-white/10">
                    {d.sessions.slice(0, 6).map((s) => (
                      <div key={s.session_id} className="grid gap-2 p-5 sm:grid-cols-[1fr_1fr_auto] sm:items-center">
                        <div>
                          <p className="font-medium">{roomName(s.classroom_id)}</p>
                          <p className="text-sm text-gray-400">
                            {subjectName(s.subject_id)} · {s.session_id}
                          </p>
                        </div>
                        <p className="text-sm text-gray-300">{formatDateTime(s.start_time)}</p>
                        <div className="flex items-center gap-2">
                          <span className="rounded-full bg-white/10 px-3 py-1 text-xs text-gray-300">{s.status}</span>
                          <button type="button" className={smallButton} onClick={() => navigate('Attendance Review', s.session_id)}>
                            Review
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Card>

              <Card title="How attendance works">
                <ol className="list-decimal space-y-2 p-5 pl-9 text-sm leading-6 text-gray-300">
                  <li>Start a session in Live Capture and run the AI capture.</li>
                  <li>The AI proposes present candidates and flags uncertain matches for review.</li>
                  <li>You review every record and finalize it as present or absent.</li>
                </ol>
                <p className="border-t border-white/10 p-5 text-sm leading-6 text-gray-400">
                  “Not observed” only means the camera had no evidence. It never becomes “absent” unless you decide so.
                </p>
              </Card>
            </section>
          </>
        )}
      </ApiView>
    </div>
  )
}
