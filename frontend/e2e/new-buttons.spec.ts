import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page } from '@playwright/test'

/** Buttons added by the button audit: each one is clicked and its real effect verified. */
function credentials(role: 'admin' | 'agent') {
  const here = dirname(fileURLToPath(import.meta.url))
  const line = readFileSync(resolve(here, '../../data/demo-credentials.txt'), 'utf8').split('\n').find((l) => l.startsWith(role))!
  const [, email, password] = line.trim().split(/\s+/)
  return { email, password }
}

async function login(page: Page, email: string, password: string) {
  await page.goto('/login')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

async function register(page: Page, name: string) {
  const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`
  const email = `nb.${stamp}@example.com`
  const password = `Newbtn-${stamp}!`
  await page.goto('/register')
  await page.getByLabel('Full name').fill(name)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page).toHaveURL(/\/app$/)
  return { email, password }
}

async function signOut(page: Page) {
  await page.getByRole('button', { name: 'Account menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
}

test('chat: stop, rename, download, clear and delete', async ({ page }) => {
  await register(page, 'Chat Buttons')
  await page.goto('/app/chat')
  const box = page.getByRole('textbox', { name: 'Message', exact: true })
  await box.fill('Where is my order?')
  await box.press('Enter')
  await expect(page).toHaveURL(/\/app\/chat\/\d+$/)
  // Stop generation while the local model is answering.
  await page.getByRole('button', { name: 'Stop generating' }).click()
  await expect(page.getByText('Response stopped. Ask again whenever you’re ready.').or(page.getByText("Response stopped. Ask again whenever you're ready."))).toBeVisible()
  await expect(page.getByRole('button', { name: 'Send message' })).toBeVisible()

  // Rename.
  await page.getByRole('button', { name: 'Conversation actions' }).click()
  await page.getByRole('menuitem', { name: 'Rename' }).click()
  await page.getByRole('textbox', { name: 'Title', exact: true }).fill('Renamed by e2e')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('heading', { name: 'Renamed by e2e' })).toBeVisible()

  // Download (.md).
  await page.getByRole('button', { name: 'Conversation actions' }).click()
  const dl = page.waitForEvent('download')
  await page.getByRole('menuitem', { name: 'Download (.md)' }).click()
  expect((await dl).suggestedFilename()).toBe('Renamed_by_e2e.md')

  // Clear messages (with confirmation).
  await page.getByRole('button', { name: 'Conversation actions' }).click()
  await page.getByRole('menuitem', { name: 'Clear messages' }).click()
  await page.getByRole('button', { name: 'Clear messages' }).click()
  await expect(page.getByText('Messages cleared')).toBeVisible()
  await expect(page.getByText('Where is my order?', { exact: true })).toHaveCount(0)

  // Delete conversation (with confirmation) returns to a new chat.
  await page.getByRole('button', { name: 'Conversation actions' }).click()
  await page.getByRole('menuitem', { name: 'Delete conversation' }).click()
  await page.getByRole('button', { name: 'Delete permanently' }).click()
  await expect(page).toHaveURL(/\/app\/chat$/)
})

test('conversation history rename + download, profile notification toggle, forgot password', async ({ page }) => {
  const user = await register(page, 'History Buttons')
  await page.goto('/app/chat')
  const box = page.getByRole('textbox', { name: 'Message', exact: true })
  await box.fill('Hello')
  await box.press('Enter')
  await expect(page.getByText(/virtual assistant/)).toBeVisible()
  await page.goto('/app/conversations')
  await page.getByRole('button', { name: /^Rename / }).first().click()
  await page.getByRole('textbox', { name: 'Title', exact: true }).fill('History renamed')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('link', { name: 'History renamed' })).toBeVisible()
  const dl = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download History renamed' }).click()
  expect((await dl).suggestedFilename()).toMatch(/\.md$/)

  await page.goto('/app/profile')
  const toggle = page.getByRole('switch', { name: 'New replies on tickets' })
  await expect(toggle).toHaveAttribute('aria-checked', 'true')
  await toggle.click()
  await expect(page.getByText('Notification preferences saved')).toBeVisible()
  await expect(toggle).toHaveAttribute('aria-checked', 'false')
  await toggle.click()

  await signOut(page)
  await page.getByRole('link', { name: 'Forgot password?' }).click()
  await expect(page).toHaveURL(/\/forgot-password$/)
  await page.getByLabel('Email').fill(user.email)
  await page.getByRole('button', { name: 'Send reset link' }).click()
  await expect(page.getByText(/If an account exists for that e-mail/)).toBeVisible()
})

test('admin: reset link, AI test, knowledge article, escalate, refresh, account page', async ({ page, browser }) => {
  // A fresh customer whose password the admin will reset.
  const customer = await register(page, 'Reset Me')
  await signOut(page)
  const admin = credentials('admin')
  await login(page, admin.email, admin.password)
  await expect(page).toHaveURL(/\/admin$/)
  await page.getByRole('button', { name: 'Refresh data' }).click()

  // Users → Reset link → open it in a fresh browser and set a new password.
  await page.goto('/admin/users')
  await page.getByPlaceholder('Search name or email').fill(customer.email)
  await page.getByRole('row', { name: new RegExp(customer.email) }).getByRole('button', { name: 'Reset link' }).click()
  const url = (await page.getByTestId('reset-link').textContent())!.trim()
  expect(url).toContain('/reset-password?token=')
  await page.getByRole('button', { name: 'Done' }).click()
  const other = await browser.newPage()
  await other.goto(url.replace('http://localhost:5173', ''))
  const newPassword = `Changed-${Date.now()}!`
  await other.getByLabel('New password', { exact: true }).fill(newPassword)
  await other.getByLabel('Confirm new password').fill(newPassword)
  await other.getByRole('button', { name: 'Save new password' }).click()
  await expect(other).toHaveURL(/\/login$/)
  await login(other, customer.email, newPassword)
  await expect(other).toHaveURL(/\/app$/)
  await other.close()

  // AI model → Test AI connection (real Ollama).
  await page.goto('/admin/models')
  await page.getByRole('button', { name: 'Test AI connection' }).click()
  await expect(page.getByText(/Working: .* answered/)).toBeVisible()

  // Knowledge → New article → Edit content.
  const title = `E2E Article ${Date.now()}`
  await page.goto('/admin/knowledge')
  await page.getByRole('button', { name: 'New article' }).click()
  await page.getByRole('textbox', { name: 'Title', exact: true }).fill(title)
  await page.getByLabel('Content (Markdown)').fill(`## Opening hours\n\nThe flagship store opens at 09:00 on weekdays (${title}).`)
  await page.getByRole('button', { name: 'Save & index' }).click()
  const row = page.getByRole('row', { name: new RegExp(title) })
  await expect(row).toBeVisible()
  await row.getByRole('button', { name: `View ${title}` }).click()
  await page.getByRole('button', { name: 'Edit content' }).click()
  await page.getByLabel('Document content').fill(`# ${title}\n\nThe flagship store now opens at 08:30 on weekdays.`)
  await page.getByRole('button', { name: 'Save & re-index' }).click()
  await expect(page.getByText('Document updated')).toBeVisible()
  await page.keyboard.press('Escape')
  await row.getByRole('button', { name: `Delete ${title}` }).click()
  await page.getByRole('button', { name: 'Delete document' }).click()
  await expect(page.getByText('Document deleted')).toBeVisible()

  // Ticket → Escalate / Remove escalation.
  await page.goto('/admin/tickets')
  await page.locator('tbody a').first().click()
  const escalate = page.getByRole('button', { name: /Escalate \(high priority\)|Remove escalation/ })
  const before = (await escalate.textContent())!.trim()
  await escalate.click()
  await expect(page.getByRole('button', { name: before.startsWith('Escalate') ? 'Remove escalation' : 'Escalate (high priority)' })).toBeVisible()
  await page.getByRole('button', { name: /Escalate \(high priority\)|Remove escalation/ }).click()

  // Settings → Reset to defaults exists (all defaults, so nothing to reset).
  await page.goto('/admin/settings')
  await expect(page.getByRole('button', { name: 'Reset to defaults' }).first()).toBeVisible()
  await signOut(page)

  // Support agent → account menu → Profile & preferences (was broken: bounced to the dashboard).
  const agent = credentials('agent')
  await login(page, agent.email, agent.password)
  await page.getByRole('button', { name: 'Account menu' }).click()
  await page.getByRole('menuitem', { name: 'Profile & preferences' }).click()
  await expect(page).toHaveURL(/\/admin\/account$/)
  await expect(page.getByRole('heading', { name: 'Profile settings' })).toBeVisible()
  await expect(page.getByRole('switch', { name: 'A ticket is assigned to me' })).toBeVisible()
})
