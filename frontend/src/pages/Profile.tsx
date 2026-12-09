import { useAuth } from '../auth/AuthContext'
import {
  Card, PageHeader, secondaryButton,
} from '../components/ui/kit'
import { formatDateTime } from '../utils/format'

export default function Profile() {
  const { user, logout } = useAuth()
  if (!user) return null
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Account" title="Profile" subtitle="Your account details" />
      <Card>
        <dl className="grid gap-x-6 gap-y-3 p-5 text-sm sm:grid-cols-[160px_1fr]">
          <dt className="text-gray-400">Name</dt><dd>{user.full_name}</dd>
          <dt className="text-gray-400">Username</dt><dd>{user.username}</dd>
          <dt className="text-gray-400">Email</dt><dd>{user.email}</dd>
          <dt className="text-gray-400">Role</dt><dd className="capitalize">{user.role}</dd>
          <dt className="text-gray-400">Member since</dt><dd>{formatDateTime(user.created_at)}</dd>
        </dl>
        <div className="border-t border-white/10 p-5">
          <button type="button" className={secondaryButton} onClick={logout}>Sign out</button>
        </div>
      </Card>
    </div>
  )
}
