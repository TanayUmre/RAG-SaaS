import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
import AxeBuilder from '@axe-core/playwright'
import { chromium } from 'playwright'

const origin = process.env.FOLIO_TEST_URL || 'http://127.0.0.1:5173'
const username = 'folio_' + Date.now().toString(36)
const password = 'browser-test-local-only'
const filename = 'Warranty policy.pdf'
const output = process.env.FOLIO_SCREENSHOTS || 'test-results'
const consoleErrors = []

function samplePdf() {
  const stream = 'BT /F1 12 Tf 72 720 Td (The warranty lasts 37 days from delivery.) Tj ET'
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    '<< /Length ' + stream.length + ' >>\nstream\n' + stream + '\nendstream',
  ]
  let file = '%PDF-1.4\n'
  const offsets = objects.map((object, index) => {
    const offset = file.length
    file += (index + 1) + ' 0 obj\n' + object + '\nendobj\n'
    return offset
  })
  const index = file.length
  file += 'xref\n0 6\n0000000000 65535 f \n' +
    offsets.map((offset) => String(offset).padStart(10, '0') + ' 00000 n \n').join('') +
    'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n' + index + '\n%%EOF\n'
  return Buffer.from(file)
}

async function noOverflow(page, width, height) {
  await page.setViewportSize({ width, height })
  const dimensions = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth])
  assert.ok(dimensions[0] <= dimensions[1], 'Page has horizontal overflow at ' + width + 'px')
}

async function audit(page, screen) {
  const report = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()
  assert.deepEqual(report.violations.map(({ id, nodes }) => ({ id, nodes: nodes.map((node) => node.target) })), [], screen)
}

const browser = await chromium.launch({
  channel: process.env.PLAYWRIGHT_CHANNEL === 'bundled'
    ? undefined : process.env.PLAYWRIGHT_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined),
  headless: true,
})
try {
  await mkdir(output, { recursive: true })
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' })
  const page = await context.newPage()
  page.on('pageerror', (error) => consoleErrors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text() + ' ' + message.location().url)
  })
  page.on('requestfailed', (request) => {
    if (request.failure()?.errorText !== 'net::ERR_ABORTED') consoleErrors.push(request.failure()?.errorText + ' ' + request.url())
  })
  await page.goto(origin)
  await page.getByRole('heading', { name: 'Sign in to Folio' }).waitFor()
  await page.keyboard.press('Tab')
  assert.equal(await page.evaluate(() => document.activeElement.textContent), 'Skip to Main Content')
  await page.getByRole('heading', { name: 'Sign in to Folio' }).click()
  await page.screenshot({ path: output + '/sign-in-desktop.png', fullPage: true })
  await audit(page, 'Sign in')
  await noOverflow(page, 768, 900)
  await noOverflow(page, 375, 812)
  await page.screenshot({ path: output + '/sign-in-mobile.png', fullPage: true })
  await page.setViewportSize({ width: 1440, height: 900 })

  await page.getByRole('link', { name: 'Create an Account' }).click()
  await page.getByRole('heading', { name: 'Create your account' }).waitFor()
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Password', { exact: true }).fill(password)
  const registration = page.waitForResponse((response) => response.url().endsWith('/auth/register'), { timeout: 10000 })
  const registrationResult = registration.catch(() => null)
  await page.getByRole('button', { name: 'Create Account' }).click()
  const registered = await registrationResult
  if (!registered) {
    console.log('Registration validation:', await page.locator('form input').evaluateAll((inputs) =>
      inputs.map(({ name, validity, validationMessage }) => ({ name, valid: validity.valid, validationMessage }))))
    console.log('Browser errors:', consoleErrors)
    await page.screenshot({ path: output + '/registration-error.png' })
  }
  assert.equal(registered?.status(), 201)
  await page.getByRole('heading', { name: 'Ask your documents.' }).waitFor()
  await page.screenshot({ path: output + '/workspace-empty-desktop.png' })
  assert.equal(await page.getByRole('button', { name: 'Send question' }).isDisabled(), true)

  const upload = page.waitForResponse((response) => response.url().endsWith('/upload'))
  await page.locator('input[type=file]').setInputFiles({ name: filename, mimeType: 'application/pdf', buffer: samplePdf() })
  const uploadResponse = await upload
  assert.equal(uploadResponse.status(), 201)
  const metadata = await uploadResponse.json()
  if (process.env.FOLIO_EXPECT === 'generated') assert.equal(metadata.index_status, 'ready')
  if (process.env.FOLIO_EXPECT === 'excerpts') assert.equal(metadata.index_status, 'pending')
  await page.getByText(filename, { exact: true }).waitFor()

  if (metadata.index_status === 'pending') {
    const retry = page.waitForResponse((response) => response.url().endsWith('/index'))
    await page.getByRole('button', { name: 'Retry indexing ' + filename }).click()
    assert.equal((await retry).status(), 200)
  }
  await page.getByRole('button', { name: 'Find requirements' }).click()
  assert.match(await page.getByLabel('Question for your PDFs').inputValue(), /requirements/)
  await page.getByLabel('Question for your PDFs').fill('How long does the warranty last?')
  await page.getByLabel('Question for your PDFs').press('Enter')
  await page.getByRole('heading', { name: 'Sources' }).waitFor({ timeout: 45000 })
  await page.getByText('Page 1', { exact: true }).waitFor()
  assert.match(await page.locator('.answer-text').textContent(), /37/)
  if (metadata.index_status === 'pending') await page.getByText('Matching Passages', { exact: true }).waitFor()
  if (process.env.FOLIO_EXPECT === 'generated') assert.equal(await page.getByText('Matching Passages', { exact: true }).count(), 0)
  await page.screenshot({ path: output + '/answer-desktop.png' })
  await audit(page, 'Answer workspace')

  await noOverflow(page, 1024, 768)
  await noOverflow(page, 768, 900)
  await noOverflow(page, 375, 812)
  await page.screenshot({ path: output + '/answer-mobile.png' })
  await page.getByRole('button', { name: 'Open document library', exact: true }).click()
  const library = page.getByRole('dialog', { name: 'Document Library' })
  await library.getByText(filename, { exact: true }).waitFor()
  await page.screenshot({ path: output + '/library-mobile.png' })
  await audit(page, 'Mobile library')
  await page.keyboard.press('Escape')
  await library.waitFor({ state: 'hidden' })
  await page.getByRole('button', { name: 'Open document library', exact: true }).click()
  await library.getByRole('button', { name: 'Delete ' + filename }).click()
  const deletion = page.getByRole('dialog', { name: 'Delete PDF' })
  await deletion.getByRole('button', { name: 'Cancel' }).click()
  await library.getByText(filename, { exact: true }).waitFor()
  await library.getByRole('button', { name: 'Delete ' + filename }).click()
  const deleted = page.waitForResponse((response) => response.request().method() === 'DELETE')
  await deletion.getByRole('button', { name: 'Delete PDF', exact: true }).click()
  assert.equal((await deleted).status(), 204)
  await library.getByText('Add a PDF to start your library.').waitFor()
  await library.getByRole('button', { name: 'Sign out' }).click()

  await page.getByRole('heading', { name: 'Sign in to Folio' }).waitFor()
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  await page.getByRole('heading', { name: 'Ask your documents.' }).waitFor()
  await page.reload()
  await page.getByRole('heading', { name: 'Ask your documents.' }).waitFor()
  await noOverflow(page, 320, 780)
  assert.deepEqual(consoleErrors, [])
  console.log('Browser verification passed: registration, login, session restore, upload, indexing, streaming and citations, mobile library, deletion, accessibility, and console checks.')
} finally {
  await browser.close()
}
