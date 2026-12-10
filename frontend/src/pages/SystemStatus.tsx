import { ApiView, Card, PageHeader, secondaryButton } from '../components/ui/kit'
import { useApi } from '../hooks/useApi'
import { api } from '../services/endpoints'

type Row = { name: string; ok: boolean | null; detail: string; info?: boolean }

export default function SystemStatus() {
  const state = useApi(async () => {
    const settle = async <T,>(p: Promise<T>) => {
      try {
        return { value: await p, error: null as string | null }
      } catch (err) {
        return { value: null, error: err instanceof Error ? err.message : 'Unavailable' }
      }
    }
    const [health, ai, aiHealth, sync, hw] = await Promise.all([
      settle(api.system.health()), settle(api.system.aiStatus()), settle(api.system.aiHealth()), settle(api.system.syncStatus()),
      settle(api.system.hardware()),
    ])
    const rows: Row[] = [
      { name: 'Backend API', ok: health.value?.status === 'ok', detail: health.error ?? `${health.value?.service} ${health.value?.version ?? ''}` },
      { name: 'AI engine', ok: ai.value?.status === 'HEALTHY', detail: ai.error ?? `${ai.value?.status}` },
      {
        name: 'Face detector',
        ok: ai.value ? String(ai.value.components?.detector ?? '').includes('ready') : null,
        detail: ai.value?.components?.detector ?? '—',
      },
      {
        name: 'Face recognizer',
        ok: ai.value ? String(ai.value.components?.encoder ?? '').includes('ready') : null,
        detail: ai.value?.components?.encoder ?? '—',
      },
      {
        name: 'Camera pipeline (test feed)',
        ok: aiHealth.value?.camera_ready ?? null,
        detail: aiHealth.error ?? (aiHealth.value?.camera_ready ? 'Ready' : 'Not ready'),
      },
      {
        name: 'Capture device (HAL)',
        ok: hw.value ? hw.value.device.healthy : null,
        detail: hw.error ?? `${hw.value?.configured_source} · ${hw.value?.device.driver ?? '—'} · ${
          hw.value?.device.resolution ?? hw.value?.device.status
        } · indicator: ${hw.value?.indicator}`,
      },
      {
        name: 'Available drivers',
        ok: null,
        info: true,
        detail: hw.value ? Object.entries(hw.value.drivers).map(([k, v]) => `${k}: ${v}`).join(' · ') : '—',
      },
      { name: 'Offline sync', ok: sync.value?.status === 'ready', detail: sync.error ?? `${sync.value?.status ?? '—'}` },
    ]
    return rows
  })

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Operations" title="System Status" subtitle="Live readiness of each part of the system"
        aside={<button type="button" className={secondaryButton} onClick={state.reload}>Refresh</button>} />
      <ApiView loading={state.loading && !state.data} error={state.error} onRetry={state.reload}>
        <Card>
          <ul className="divide-y divide-white/10">
            {(state.data ?? []).map((row) => (
              <li key={row.name} className="flex flex-wrap items-center justify-between gap-3 p-5">
                <div>
                  <p className="font-medium">{row.name}</p>
                  <p className="mt-1 break-all text-sm text-gray-400">{row.detail}</p>
                </div>
                {!row.info && <span className={`rounded-full px-3 py-1 text-xs ${
                  row.ok === null ? 'bg-white/10 text-gray-300' : row.ok ? 'bg-emerald-500/15 text-emerald-200' : 'bg-red-500/15 text-red-200'
                }`}>
                  {row.ok === null ? 'Unknown' : row.ok ? 'Operational' : 'Attention'}
                </span>}
              </li>
            ))}
          </ul>
        </Card>
      </ApiView>
    </div>
  )
}
