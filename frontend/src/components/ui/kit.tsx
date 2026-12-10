import type { ReactNode } from 'react'
import type { ApiError } from '../../services/api'
import type { AttendanceStatus } from '../../services/types'
import FeedbackState from './FeedbackState'

export const inputClass =
  'w-full rounded-lg border border-white/10 bg-[#0d0d0f] px-3 py-2 text-sm text-white outline-none focus:border-[#cd202c]'
export const primaryButton =
  'rounded-lg bg-[#cd202c] px-4 py-2 text-sm font-semibold text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-40'
export const secondaryButton =
  'rounded-lg border border-white/10 px-4 py-2 text-sm text-gray-300 hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-40'
export const dangerButton =
  'rounded-md border border-red-500/30 px-3 py-1 text-xs text-red-200 hover:bg-red-500/10 disabled:opacity-40'
export const smallButton = 'rounded-md border border-white/10 px-3 py-1 text-xs hover:bg-white/10 disabled:opacity-40'

export function PageHeader({ eyebrow, title, subtitle, aside }: {
  eyebrow: string
  title: string
  subtitle?: string
  aside?: ReactNode
}) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div>
        <p className="text-sm text-gray-400">{eyebrow}</p>
        <h2 className="mt-1 text-2xl font-semibold">{title}</h2>
        {subtitle && <p className="mt-1 text-sm text-gray-400">{subtitle}</p>}
      </div>
      {aside}
    </header>
  )
}

export function Card({ title, subtitle, actions, children, className = '' }: {
  title?: string
  subtitle?: string
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`overflow-hidden rounded-xl border border-white/10 bg-[#18181b] ${className}`}>
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-white/10 p-5">
          <div>
            {title && <h3 className="font-semibold">{title}</h3>}
            {subtitle && <p className="mt-1 text-sm text-gray-400">{subtitle}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  )
}

export function Stat({ label, value, tone = 'default' }: {
  label: string
  value: ReactNode
  tone?: 'default' | 'good' | 'warn' | 'muted'
}) {
  const tones = {
    default: 'border-white/10 bg-[#18181b]',
    good: 'border-emerald-500/20 bg-emerald-500/10',
    warn: 'border-amber-500/20 bg-amber-500/10',
    muted: 'border-white/10 bg-white/5',
  }
  return (
    <article className={`rounded-xl border p-5 ${tones[tone]}`}>
      <p className="text-sm text-gray-400">{label}</p>
      <p className="mt-3 text-3xl font-semibold">{value}</p>
    </article>
  )
}

/** Shows the API state: loading, offline, permission denied or error, else the children. */
export function ApiView({ loading, error, empty, emptyMessage, onRetry, children }: {
  loading: boolean
  error: ApiError | null
  empty?: boolean
  emptyMessage?: string
  onRetry?: () => void
  children: ReactNode
}) {
  if (error) {
    if (error.offline) return <FeedbackState kind="offline" message={error.message} />
    if (error.status === 403) return <FeedbackState kind="permission-denied" message={error.message} />
    return <FeedbackState kind="error" message={error.message} onRetry={onRetry} />
  }
  if (loading) return <FeedbackState kind="loading" />
  if (empty) return <FeedbackState kind="empty" message={emptyMessage} />
  return <>{children}</>
}

// Distinct look for each attendance state. NOT_OBSERVED is neutral grey, never styled like ABSENT.
const statusStyles: Record<AttendanceStatus, { label: string; className: string }> = {
  PRESENT_CANDIDATE: { label: 'Present candidate', className: 'bg-emerald-500/15 text-emerald-200' },
  NEEDS_REVIEW: { label: 'Needs review', className: 'bg-amber-500/15 text-amber-200' },
  NOT_OBSERVED: { label: 'Not observed', className: 'bg-white/10 text-gray-300' },
  PRESENT: { label: 'Present (final)', className: 'bg-green-600/30 text-green-100' },
  ABSENT: { label: 'Absent (final)', className: 'bg-red-600/25 text-red-100' },
}

export function StatusBadge({ status }: { status: AttendanceStatus }) {
  const style = statusStyles[status] ?? { label: status, className: 'bg-white/10 text-gray-300' }
  return <span className={`whitespace-nowrap rounded-full px-3 py-1 text-xs ${style.className}`}>{style.label}</span>
}

export function Notice({ tone = 'info', children }: { tone?: 'info' | 'good' | 'bad'; children: ReactNode }) {
  const tones = {
    info: 'border-white/10 bg-black/20 text-gray-300',
    good: 'border-green-500/20 bg-green-500/10 text-green-200',
    bad: 'border-red-500/30 bg-red-500/10 text-red-200',
  }
  return (
    <p role={tone === 'bad' ? 'alert' : 'status'} className={`rounded-lg border p-3 text-sm ${tones[tone]}`}>
      {children}
    </p>
  )
}

export function Modal({ title, subtitle, onClose, children }: {
  title: string
  subtitle?: string
  onClose: () => void
  children: ReactNode
}) {
  return (
    <div className="fixed inset-0 z-10 grid place-items-center bg-black/70 p-4" onClick={onClose}>
      <section
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg rounded-xl border border-white/10 bg-[#18181b] p-6"
      >
        <h3 className="text-lg font-semibold">{title}</h3>
        {subtitle && <p className="mt-1 text-sm text-gray-400">{subtitle}</p>}
        <div className="mt-5">{children}</div>
      </section>
    </div>
  )
}

export function Field({ label, htmlFor, children }: { label: string; htmlFor: string; children: ReactNode }) {
  return (
    <div>
      <label htmlFor={htmlFor} className="mb-1 block text-sm text-gray-300">
        {label}
      </label>
      {children}
    </div>
  )
}
