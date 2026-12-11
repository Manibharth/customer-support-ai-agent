import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

function adminCredentials(): { email: string; password: string } {
  if (process.env.E2E_ADMIN_EMAIL && process.env.E2E_ADMIN_PASSWORD) {
    return { email: process.env.E2E_ADMIN_EMAIL, password: process.env.E2E_ADMIN_PASSWORD }
  }
  const here = dirname(fileURLToPath(import.meta.url))
  const line = readFileSync(resolve(here, '../../data/demo-credentials.txt'), 'utf8').split('\n').find((l) => l.startsWith('admin'))
  if (!line) throw new Error('Set E2E_ADMIN_EMAIL/E2E_ADMIN_PASSWORD or run make seed')
  const [, email, password] = line.trim().split(/\s+/)
  return { email, password }
}

test('admin creates, uses and revokes an API key', async ({ page, request }) => {
  const admin = adminCredentials()
  await page.goto('/login')
  await page.getByLabel('Email').fill(admin.email)
  await page.getByLabel('Password', { exact: true }).fill(admin.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/admin$/)

  await page.getByRole('link', { name: 'API Keys', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'API keys', exact: true })).toBeVisible()
  const name = `E2E key ${Date.now()}`
  await page.getByRole('button', { name: 'Create API key' }).click()
  await page.getByLabel('Name').fill(name)
  await page.getByLabel('Access').selectOption('read')
  await page.getByRole('button', { name: 'Create key' }).click()

  const key = (await page.getByTestId('new-api-key').textContent())!.trim()
  expect(key).toMatch(/^csa_/)
  await page.getByRole('button', { name: 'Copy API key' }).click()
  await page.getByRole('button', { name: 'Done' }).click()
  await expect(page.getByRole('cell', { name: new RegExp(name) })).toBeVisible()

  // The key works against the API (through the dev proxy) and is read-only.
  const me = await request.get('/api/v1/auth/me', { headers: { 'X-API-Key': key } })
  expect(me.status()).toBe(200)
  expect((await me.json()).email).toBe(admin.email)
  const write = await request.post('/api/v1/admin/users', { headers: { 'X-API-Key': key }, data: {} })
  expect(write.status()).toBe(403)

  // Revoke it from the UI; it stops working immediately.
  await page.getByRole('row', { name: new RegExp(name) }).getByRole('button', { name: 'Revoke' }).click()
  await page.getByRole('button', { name: 'Revoke key' }).click()
  await expect(page.getByText('API key revoked')).toBeVisible()
  const after = await request.get('/api/v1/auth/me', { headers: { 'X-API-Key': key } })
  expect(after.status()).toBe(401)
})
