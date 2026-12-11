import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page } from '@playwright/test'

/**
 * Smoke test for every page and the main buttons on it: no JavaScript errors, no failed API
 * calls, and each navigation/action button actually does something.
 */
function adminCredentials() {
  if (process.env.E2E_ADMIN_EMAIL && process.env.E2E_ADMIN_PASSWORD) return { email: process.env.E2E_ADMIN_EMAIL, password: process.env.E2E_ADMIN_PASSWORD }
  const here = dirname(fileURLToPath(import.meta.url))
  const line = readFileSync(resolve(here, '../../data/demo-credentials.txt'), 'utf8').split('\n').find((l) => l.startsWith('admin'))!
  const [, email, password] = line.trim().split(/\s+/)
  return { email, password }
}

function watchForProblems(page: Page) {
  const problems: string[] = []
  page.on('pageerror', (e) => problems.push(`JS error: ${e.message}`))
  page.on('response', (r) => {
    if (r.url().includes('/api/') && r.status() >= 400) problems.push(`${r.request().method()} ${new URL(r.url()).pathname} -> ${r.status()}`)
  })
  return problems
}

async function visitAll(page: Page, routes: string[], problems: string[]) {
  for (const route of routes) {
    await page.goto(route)
    // Some pages poll for live data, so don't wait forever for a fully idle network.
    await page.waitForLoadState('networkidle', { timeout: 10_000 }).catch(() => undefined)
    await expect(page.locator('main h1').first(), `heading on ${route}`).toBeVisible()
  }
  expect(problems, 'no JS errors or failed API calls').toEqual([])
}

test('every customer page loads and its buttons work', async ({ page }) => {
  const stamp = Date.now()
  await page.goto('/register')
  await page.getByLabel('Full name').fill('Button Tester')
  await page.getByLabel('Email').fill(`buttons.${stamp}@example.com`)
  await page.getByLabel('Password', { exact: true }).fill(`Buttons-${stamp}!`)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page).toHaveURL(/\/app$/)
  const problems = watchForProblems(page)

  await visitAll(page, ['/app', '/app/conversations', '/app/tickets', '/app/tickets/new', '/app/orders', '/app/refunds', '/app/help', '/app/profile'], problems)

  // Link-style buttons (previously <button> nested in <a>) navigate.
  await page.goto('/app/conversations')
  await page.getByRole('link', { name: 'New conversation' }).click()
  await expect(page).toHaveURL(/\/app\/chat$/)
  await page.goto('/app/tickets')
  await page.getByRole('link', { name: 'New ticket' }).click()
  await expect(page).toHaveURL(/\/app\/tickets\/new$/)
  await page.goto('/app/tickets')
  await page.getByRole('link', { name: 'Create ticket' }).click()
  await expect(page).toHaveURL(/\/app\/tickets\/new$/)
  await page.goto('/app/help')
  await page.locator('main a[href^="/app/help/"]').first().click()
  await page.getByRole('link', { name: 'Ask the assistant' }).click()
  await expect(page).toHaveURL(/\/app\/chat$/)
  await page.goto('/app/orders')
  await page.locator('tbody a').first().click()
  await expect(page).toHaveURL(/\/app\/orders\/\d+$/)
  await page.getByRole('link', { name: 'Ask the assistant' }).click()
  await expect(page).toHaveURL(/\/app\/chat$/)

  // Top bar and sidebar controls.
  const html = page.locator('html')
  const wasDark = await html.evaluate((el) => el.classList.contains('dark'))
  await page.getByRole('button', { name: /Switch to (dark|light) mode/ }).click()
  expect(await html.evaluate((el) => el.classList.contains('dark'))).toBe(!wasDark)
  await page.getByRole('button', { name: /Notifications/ }).click()
  await expect(page.getByText('Mark all read')).toBeVisible()
  await page.getByRole('button', { name: 'Account menu' }).click()
  await expect(page.getByRole('menuitem', { name: 'Sign out' })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: /Collapse sidebar|Expand sidebar/ }).click()
  await page.getByRole('button', { name: /Collapse sidebar|Expand sidebar/ }).click()

  // Form buttons: create a ticket from the New ticket page.
  await page.goto('/app/tickets/new')
  await page.getByLabel('Subject').fill('Button test ticket')
  await page.getByLabel('Description').fill('Checking that the create ticket button works.')
  await page.getByRole('button', { name: 'Create ticket' }).click()
  await expect(page).toHaveURL(/\/app\/tickets\/\d+$/)
  await page.getByLabel('Reply').fill('A follow-up from the customer.')
  await page.getByRole('button', { name: 'Send reply' }).click()
  await expect(page.getByText('A follow-up from the customer.')).toBeVisible()

  expect(problems, 'no JS errors or failed API calls').toEqual([])
})

test('every admin page loads and its buttons work', async ({ page }) => {
  const admin = adminCredentials()
  await page.goto('/login')
  await page.getByLabel('Email').fill(admin.email)
  await page.getByLabel('Password', { exact: true }).fill(admin.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/admin$/)
  const problems = watchForProblems(page)

  await visitAll(page, ['/admin', '/admin/inbox', '/admin/conversations', '/admin/tickets', '/admin/customers', '/admin/orders',
    '/admin/refunds', '/admin/knowledge', '/admin/agents', '/admin/models', '/admin/analytics', '/admin/users', '/admin/api-keys',
    '/admin/logs', '/admin/settings'], problems)

  // Export CSV downloads a file.
  await page.goto('/admin')
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Export CSV' }).click()
  expect((await download).suggestedFilename()).toMatch(/\.csv$/)
  // Date presets, knowledge retrieval tester, log tabs, detail pages.
  await page.getByRole('button', { name: '7d' }).click()
  await page.goto('/admin/knowledge')
  await page.getByLabel('Test query').fill('refund policy')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(page.getByText(/mode: /)).toBeVisible()
  await page.goto('/admin/logs')
  await page.getByRole('tab', { name: /AI agent log/ }).click()
  await page.goto('/admin/customers')
  await page.locator('tbody a').first().click()
  await expect(page).toHaveURL(/\/admin\/customers\/\d+$/)
  await page.goto('/admin/tickets')
  await page.locator('tbody a').first().click()
  await expect(page).toHaveURL(/\/admin\/tickets\/\d+$/)
  await page.getByRole('button', { name: 'Assign to me' }).click().catch(() => undefined)
  await expect(page.getByText('Manage ticket')).toBeVisible()

  expect(problems, 'no JS errors or failed API calls').toEqual([])
})
