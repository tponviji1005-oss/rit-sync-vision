/*
 * Browser test of the laptop camera Demo dashboard against a running stack with DEMO_MODE on.
 *
 *   node scripts/demo_dashboard_test.cjs
 *
 * Chromium gets a fake camera that plays FAKE_CAMERA (a .y4m clip of the public-domain sample
 * face, made by scripts/run_demo.py). The test opens the demo with the "Try the demo" button on the
 * sign-in screen, enrolls the face from the webcam with consent, runs a live capture, checks the
 * live recognition and statistics, stops, reviews and finalizes. It then checks the teacher still
 * gets the normal app.
 * Environment variables (defaults in brackets):
 *   UI_URL [http://localhost:5173]  TEACHER_USER [teacher1]  TEACHER_PASS [TeacherPass123!]
 *   FAKE_CAMERA  SHOTS_DIR (optional)
 */
const { chromium } = require('playwright')
const path = require('path')

const env = (k, d) => process.env[k] ?? d
const UI = env('UI_URL', 'http://localhost:5173')
const SHOTS = process.env.SHOTS_DIR

let step = 0
async function shot(page, name) {
  step += 1
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `demo-${String(step).padStart(2, '0')}-${name}.png`), fullPage: true })
}

async function signIn(page, user, pass) {
  await page.goto(UI)
  await page.getByLabel('Username or email').fill(user)
  await page.getByLabel('Password').fill(pass)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

;(async () => {
  if (!process.env.FAKE_CAMERA) throw new Error('FAKE_CAMERA must point at a .y4m clip')
  const browser = await chromium.launch({
    args: [
      '--use-fake-ui-for-media-stream',
      '--use-fake-device-for-media-stream',
      `--use-file-for-fake-video-capture=${process.env.FAKE_CAMERA}`,
    ],
  })
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, permissions: ['camera'] })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  try {
    // 1. "Try the demo" on the sign-in screen opens the Demo dashboard, not the teacher app
    await page.goto(UI)
    await page.getByRole('button', { name: 'Try the demo' }).click()
    await page.getByRole('heading', { name: /Live demo/ }).waitFor()
    if (await page.getByRole('navigation', { name: 'Main navigation' }).count()) throw new Error('teacher navigation shown to the demo account')
    await shot(page, 'demo-dashboard')

    // 2. Camera on, enroll from the webcam with consent
    await page.getByRole('button', { name: 'Turn on camera' }).click()
    await page.getByRole('button', { name: 'Start capture' }).waitFor()
    await page.getByLabel('First name').fill('Astro')
    await page.getByLabel('Last name').fill('Naut')
    await page.getByRole('checkbox').check()
    await page.getByRole('button', { name: 'Take 3 snapshots and enroll' }).click()
    await page.getByText(/Astro Naut is enrolled/).waitFor({ timeout: 30000 })
    await page.getByText(/· face enrolled/).waitFor()
    await shot(page, 'enrolled')

    // 3. Live capture: the enrolled face is recognized while the camera runs
    await page.getByRole('button', { name: 'Start capture' }).click()
    await page.getByText('Capturing', { exact: true }).waitFor({ timeout: 20000 })
    await page.locator('li', { hasText: 'first seen at' }).filter({ hasText: 'Astro Naut' }).waitFor({ timeout: 30000 })
    const fps = Number(await page.locator('div', { hasText: /^Frames per second/ }).locator('p').nth(1).textContent())
    if (!(fps > 0)) throw new Error(`frames per second not shown (${fps})`)
    await shot(page, 'live-recognized')

    // 4. Stop early, then the run summary and the review come up
    await page.getByRole('button', { name: 'Stop early' }).click()
    await page.getByRole('heading', { name: 'Run summary' }).waitFor({ timeout: 30000 })
    await page.getByText('STOPPED', { exact: true }).waitFor()
    await page.getByText('Present candidate', { exact: true }).waitFor()
    await shot(page, 'summary')

    // 5. Finalize, exactly as a teacher does
    await page.getByLabel('Decision for Astro Naut').selectOption('PRESENT')
    await page.getByRole('button', { name: 'Finalize' }).click()
    await page.getByText('Every decision is final.').waitFor()
    await page.getByText('Present (final)').waitFor()
    await shot(page, 'finalized')

    // 6. Clean up the demo person, sign out
    await page.getByRole('button', { name: 'Remove' }).first().click()
    await page.getByText(/No demo people yet/).waitFor()
    await page.getByRole('button', { name: 'Sign out' }).click()

    // 7. A teacher still gets the normal app, with no demo data in it
    await signIn(page, env('TEACHER_USER', 'teacher1'), env('TEACHER_PASS', 'TeacherPass123!'))
    await page.getByRole('heading', { name: 'Dashboard' }).waitFor()
    await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Classes', exact: true }).click()
    await page.getByText('LH-101').first().waitFor()
    if (await page.getByText('Demo room (laptop camera)').count()) throw new Error('Demo classroom visible to a teacher')
    await shot(page, 'teacher-unchanged')

    if (errors.length) throw new Error(`page errors: ${errors.join(' | ')}`)
    console.log('Demo dashboard test passed')
  } catch (err) {
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'demo-failure.png'), fullPage: true }).catch(() => {})
    console.error('Demo dashboard test FAILED:', err.message)
    process.exitCode = 1
  } finally {
    await browser.close()
  }
})()
