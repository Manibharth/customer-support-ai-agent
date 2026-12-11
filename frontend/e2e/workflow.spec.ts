import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page } from '@playwright/test'

/** Admin credentials come from env vars or the git-ignored file written by `make seed`. */
function adminCredentials(): { email: string; password: string } {
  if (process.env.E2E_ADMIN_EMAIL && process.env.E2E_ADMIN_PASSWORD) {
    return { email: process.env.E2E_ADMIN_EMAIL, password: process.env.E2E_ADMIN_PASSWORD }
  }
  const here = dirname(fileURLToPath(import.meta.url))
  const file = readFileSync(resolve(here, '../../data/demo-credentials.txt'), 'utf8')
  const line = file.split('\n').find((l) => l.startsWith('admin'))
  if (!line) throw new Error('No admin in data/demo-credentials.txt — run make seed or set E2E_ADMIN_EMAIL/PASSWORD')
  const [, email, password] = line.trim().split(/\s+/)
  return { email, password }
}

async function login(page: Page, email: string, password: string) {
  await page.goto('/login')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

async function signOut(page: Page) {
  await page.getByRole('button', { name: 'Account menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
}

test('complete customer support workflow: register → chat (RAG) → escalate → agent resolves', async ({ page }) => {
  const stamp = Date.now()
  const email = `e2e.${stamp}@example.com`
  const password = `E2e-${stamp}-Pass!`

  // 1. Register a new customer (gets clearly labelled demo orders).
  await page.goto('/register')
  await page.getByLabel('Full name').fill('E2E Customer')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page).toHaveURL(/\/app$/)
  await expect(page.getByRole('heading', { name: /Welcome back, E2E/ })).toBeVisible()

  // 2. Orders page shows demo orders.
  await page.getByRole('link', { name: 'Orders', exact: true }).first().click()
  await expect(page.getByRole('heading', { name: 'Order history' })).toBeVisible()
  await expect(page.locator('tbody tr')).toHaveCount(5)

  // 3. Ask the AI a knowledge-base question (real local model) and get a cited answer.
  await page.getByRole('link', { name: 'AI Support Chat' }).click()
  await page.getByRole('textbox', { name: 'Message', exact: true }).fill('What is your return policy?')
  await page.getByRole('textbox', { name: 'Message', exact: true }).press('Enter')
  await expect(page).toHaveURL(/\/app\/chat\/\d+$/)
  const answer = page.getByText('FAQ agent').first()
  await expect(answer).toBeVisible()
  await expect(page.getByRole('button', { name: /Refund And Return Policy/ })).toBeVisible()
  await expect(page.getByText(/30/).last()).toBeVisible()

  // 4. Order lookup uses the customer's own data.
  await page.getByRole('textbox', { name: 'Message', exact: true }).fill('Where is my order?')
  await page.getByRole('textbox', { name: 'Message', exact: true }).press('Enter')
  await expect(page.getByText('Order agent').first()).toBeVisible()
  // A real LLM may phrase it differently, but it must cite a real order or tracking number.
  await expect(page.getByText(/ORD-\d+|DEMO-TRK-\d+/).last()).toBeVisible()

  // 5. Request a human: ticket created and assigned.
  await page.getByRole('button', { name: /Talk to a human/ }).first().click()
  await expect(page.getByText(/You're now connected to our human support queue/)).toBeVisible()
  const ticketNumber = (await page.getByText(/TCK-\d+/).last().textContent())!.match(/TCK-\d+/)![0]

  await page.getByRole('link', { name: 'My Tickets', exact: true }).click()
  await expect(page).toHaveURL(/\/app\/tickets$/)
  await expect(page.locator('tbody').getByText(ticketNumber)).toBeVisible()
  await signOut(page)

  // 6. Support staff picks it up from the inbox, replies and resolves.
  const admin = adminCredentials()
  await login(page, admin.email, admin.password)
  await expect(page).toHaveURL(/\/admin$/)
  await expect(page.getByText('AI resolution rate')).toBeVisible()
  await page.getByRole('link', { name: 'Human Support Inbox', exact: true }).click()
  await expect(page.getByText('E2E Customer').first()).toBeVisible()
  await page.goto(`/admin/tickets?q=${ticketNumber}`)
  await page.getByRole('link', { name: /Human assistance requested/ }).first().click()
  await page.getByLabel('Reply').fill('Hello from the support team — we are on it!')
  await page.getByRole('button', { name: 'Send reply' }).click()
  await expect(page.getByText('Hello from the support team — we are on it!')).toBeVisible()
  await page.getByRole('button', { name: 'Mark resolved' }).click()
  await expect(page.locator('span', { hasText: /^resolved$/ }).first()).toBeVisible()
  await signOut(page)

  // 7. The customer sees the reply and the resolved status.
  await login(page, email, password)
  await page.getByRole('link', { name: 'My Tickets', exact: true }).click()
  await expect(page).toHaveURL(/\/app\/tickets$/)
  await page.locator('tbody tr', { hasText: ticketNumber }).getByRole('link').click()
  await expect(page.getByText('Hello from the support team — we are on it!')).toBeVisible()
  await expect(page.locator('span', { hasText: /^resolved$/ }).first()).toBeVisible()
})

test('customer cannot open the admin dashboard', async ({ page }) => {
  const stamp = Date.now()
  await page.goto('/register')
  await page.getByLabel('Full name').fill('Curious Customer')
  await page.getByLabel('Email').fill(`curious.${stamp}@example.com`)
  await page.getByLabel('Password', { exact: true }).fill(`Curious-${stamp}!`)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page).toHaveURL(/\/app$/)
  await page.goto('/admin')
  await expect(page).toHaveURL(/\/app$/)
})
