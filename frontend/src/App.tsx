import { useState } from 'react'
import { useAuth } from './auth/AuthContext'
import AuthLayout from './components/layout/AuthLayout'
import DashboardLayout from './components/layout/DashboardLayout'
import FeedbackState from './components/ui/FeedbackState'
import AttendanceRecords from './pages/AttendanceRecords'
import AttendanceReview from './pages/AttendanceReview'
import Classes from './pages/Classes'
import Dashboard from './pages/Dashboard'
import FaceRegistration from './pages/FaceRegistration'
import LiveCapture from './pages/LiveCapture'
import Login from './pages/Login'
import Profile from './pages/Profile'
import Reports from './pages/Reports'
import Settings from './pages/Settings'
import Students from './pages/Students'
import SystemStatus from './pages/SystemStatus'

export type PageName =
  | 'Dashboard'
  | 'Classes'
  | 'Students'
  | 'Face Registration'
  | 'Live Capture'
  | 'Attendance Review'
  | 'Attendance Records'
  | 'Reports'
  | 'System Status'
  | 'Settings'
  | 'Profile / Account'

export type Navigate = (page: PageName, sessionId?: string) => void

function App() {
  const { user, checking } = useAuth()
  const [activePage, setActivePage] = useState<PageName>('Dashboard')
  const [focusSession, setFocusSession] = useState<string | undefined>()

  if (checking) {
    return (
      <div className="grid min-h-screen place-items-center bg-[#0d0d0f] p-4 text-white">
        <FeedbackState kind="loading" title="Signing you in" />
      </div>
    )
  }

  if (!user) {
    return (
      <AuthLayout>
        <Login />
      </AuthLayout>
    )
  }

  const navigate: Navigate = (page, sessionId) => {
    setFocusSession(sessionId)
    setActivePage(page)
  }

  const pageContent =
    activePage === 'Dashboard' ? (
      <Dashboard navigate={navigate} />
    ) : activePage === 'Classes' ? (
      <Classes />
    ) : activePage === 'Students' ? (
      <Students />
    ) : activePage === 'Face Registration' ? (
      <FaceRegistration />
    ) : activePage === 'Live Capture' ? (
      <LiveCapture navigate={navigate} />
    ) : activePage === 'Attendance Review' ? (
      <AttendanceReview initialSession={focusSession} />
    ) : activePage === 'Attendance Records' ? (
      <AttendanceRecords navigate={navigate} />
    ) : activePage === 'Reports' ? (
      <Reports />
    ) : activePage === 'System Status' ? (
      <SystemStatus />
    ) : activePage === 'Settings' ? (
      <Settings />
    ) : (
      <Profile />
    )

  return (
    <DashboardLayout activePage={activePage} onPageChange={(p) => navigate(p)}>
      {pageContent}
    </DashboardLayout>
  )
}

export default App
