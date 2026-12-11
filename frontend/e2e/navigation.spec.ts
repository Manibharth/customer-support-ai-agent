import { expect, test } from '@playwright/test'

test('landing page and public navigation', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Customer support')
  await page.getByRole('link', { name: /Create a free account|Get started/ }).first().click()
  await expect(page).toHaveURL(/\/register$/)
  await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible()
  await page.getByRole('link', { name: 'Sign in' }).last().click()
  await expect(page).toHaveURL(/\/login$/)
})

test('protected routes redirect to login', async ({ page }) => {
  await page.goto('/app/orders')
  await expect(page).toHaveURL(/\/login$/)
  await page.goto('/admin')
  await expect(page).toHaveURL(/\/login$/)
})

test('unknown routes show a 404 page', async ({ page }) => {
  await page.goto('/definitely-not-here')
  await expect(page.getByText('Page not found')).toBeVisible()
})

test('login shows a helpful error for bad credentials', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email').fill('nobody@example.com')
  await page.getByLabel('Password', { exact: true }).fill('Wrong-password-1')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert').first()).toContainText('Invalid e-mail or password')
})
