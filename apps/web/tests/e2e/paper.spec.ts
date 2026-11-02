import { AxeBuilder } from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

const ownerEmail = process.env.E2E_OWNER_EMAIL ?? 'owner@localhost'
const ownerPassword = process.env.E2E_OWNER_PASSWORD

test.beforeEach(async ({ page }) => {
  await page.goto('/portfolio')
})

test('paper-only owner journey and accessibility', async ({ page }) => {
  test.skip(!ownerPassword, 'E2E_OWNER_PASSWORD is required for the owner journey')

  await expect(page.getByText('PAPER ONLY', { exact: true })).toBeVisible()
  await expect(page.getByText('Реальные деньги и брокерские заявки отключены')).toBeVisible()
  await page.getByLabel('Почта владельца').fill(ownerEmail)
  await page.getByLabel('Пароль').fill(ownerPassword!)
  await page.getByRole('button', { name: 'Открыть paper-данные' }).click()

  await expect(page.getByText('PAPER_AGGRESSIVE_1000')).toBeVisible()
  await expect(page.getByRole('progressbar', { name: 'Дневной убыток' })).toHaveAttribute(
    'aria-valuemax',
    '100',
  )
  await expect(page.getByRole('progressbar', { name: 'Общая просадка' })).toHaveAttribute(
    'aria-valuemax',
    '150',
  )
  await expect(page.getByRole('heading', { name: 'Открытые позиции' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'PAPER-ticket' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Отправить PAPER BUY' })).toBeEnabled()
  await expect(page.getByRole('heading', { name: 'Reconciliation' })).toBeVisible()
  await expect(page.getByText('ОШИБКА КОНФИГУРАЦИИ')).toHaveCount(0)

  const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()
  expect(results.violations).toEqual([])
})

test('@performance portfolio warm load stays within the local budget', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-chrome', 'Measured once on the desktop profile')
  await page.reload({ waitUntil: 'load' })
  const navigationMs = await page.evaluate(() => {
    const [entry] = performance.getEntriesByType('navigation') as PerformanceNavigationTiming[]
    return entry ? entry.loadEventEnd - entry.startTime : Number.POSITIVE_INFINITY
  })
  expect(navigationMs).toBeLessThan(5_000)
})
