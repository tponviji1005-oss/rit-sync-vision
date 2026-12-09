/*
 * Browser smoke test of the full teacher flow against a running stack.
 *
 *   node scripts/ui_smoke_test.cjs
 *
 * Needs: backend + Vite dev server running, Playwright with Chromium installed, an admin and
 * a teacher account, one classroom, one subject, two students (the first one's photo given in
 * FACE_IMAGE, the second never in the video), and VIDEO_NAME inside storage/videos/.
 * Environment variables (defaults in brackets):
 *   UI_URL [http://localhost:5173]  ADMIN_USER [admin]  ADMIN_PASS  TEACHER_USER [teacher1]  TEACHER_PASS
 *   SEEN_STUDENT [RIT2026CS001]  UNSEEN_STUDENT [RIT2026CS002]  FACE_IMAGE  VIDEO_NAME [demo-class.avi]
 *   SHOTS_DIR (optional: save a screenshot per step)
 */
const { chromium } = require('playwright')
const path = require('path')

const env = (k, d) => process.env[k] ?? d
const UI = env('UI_URL', 'http://localhost:5173')
const SHOTS = process.env.SHOTS_DIR
const SEEN = env('SEEN_STUDENT', 'RIT2026CS001')
const UNSEEN = env('UNSEEN_STUDENT', 'RIT2026CS002')

let step = 0
async function shot(page, name) {
  step += 1
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${String(step).padStart(2, '0')}-${name}.png`), fullPage: true })
}

async function login(page, user, pass) {
  await page.goto(UI)
  await page.getByLabel('Username or email').fill(user)
  await page.getByLabel('Password').fill(pass)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('heading', { name: 'Dashboard' }).waitFor()
}

async function go(page, name) {
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name, exact: true }).click()
}

;(async () => {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1360, height: 900 } })
  page.on('dialog', (d) => d.accept())
  try {
    // 1. Admin enrolls a face
    await login(page, env('ADMIN_USER', 'admin'), env('ADMIN_PASS', 'AdminPass123!'))
    await shot(page, 'admin-dashboard')
    await go(page, 'Face Registration')
    await page.getByLabel('Student', { exact: true }).selectOption(SEEN)
    await page.getByLabel(/^Photos/).setInputFiles(process.env.FACE_IMAGE)
    await page.getByRole('checkbox').check()
    await page.getByRole('button', { name: 'Enroll face' }).click()
    await page.getByText(/Enrolled from 1 of 1 image/).waitFor()
    await shot(page, 'face-enrolled')
    await page.getByRole('button', { name: 'Sign out' }).click()

    // 2. Teacher runs a session with the AI capture
    await login(page, env('TEACHER_USER', 'teacher1'), env('TEACHER_PASS', 'TeacherPass123!'))
    await go(page, 'Live Capture')
    await page.getByLabel('Classroom', { exact: true }).selectOption({ index: 1 })
    await page.getByLabel('Subject', { exact: true }).selectOption({ index: 1 })
    await page.getByRole('button', { name: 'Start session' }).click()
    await page.getByText(/started\. You can now run the AI capture/).waitFor()
    await page.getByLabel('Camera', { exact: true }).selectOption('custom')
    await page.getByLabel(/rtsp:\/\/ or http/).fill(env('VIDEO_NAME', 'demo-class.avi'))
    await page.getByRole('button', { name: 'Start capture' }).click()
    await page.getByText('Frames processed').waitFor({ timeout: 120000 })
    await shot(page, 'capture-finished')

    // 3. Review: AI proposals, then the teacher's decision
    await page.getByRole('button', { name: 'Review attendance' }).click()
    const seenRow = page.getByRole('row', { name: new RegExp(SEEN) })
    const unseenRow = page.getByRole('row', { name: new RegExp(UNSEEN) })
    await seenRow.getByText('Present candidate').waitFor()
    await unseenRow.getByText('Not observed').waitFor()
    await shot(page, 'review-proposals')
    await page.getByRole('button', { name: 'Mark all present candidates as present' }).click()
    await page.getByRole('button', { name: /^Finalize 1 record$/ }).click()
    await page.getByText('1 record(s) finalized.').waitFor()
    await seenRow.getByText('Present (final)').waitFor()
    await unseenRow.getByText('Not observed').waitFor() // never auto-absent
    await shot(page, 'review-finalized')

    // 4. Records page shows the session
    await go(page, 'Attendance Records')
    await page.getByRole('heading', { name: 'Attendance Records' }).waitFor()
    await shot(page, 'records')
    await go(page, 'System Status')
    await page.getByText('Face detector').waitFor()
    await page.getByText(/yunet/).waitFor()
    await shot(page, 'system-status')
    console.log('UI smoke test passed')
  } catch (err) {
    await shot(page, 'failure')
    console.error('UI smoke test FAILED:', err.message)
    process.exitCode = 1
  } finally {
    await browser.close()
  }
})()
