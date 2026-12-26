import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

async function ask(page: import('@playwright/test').Page, message: string): Promise<void> {
  await page.getByLabel('Question or fine review request').fill(message);
  await page.getByRole('button', { name: 'Run assistant' }).click();
}

async function assertNoAxeViolations(page: import('@playwright/test').Page): Promise<void> {
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([]);
}

test.describe.serial('Library Operations Agent console', () => {
  test('policy Q&A returns a cited current-policy answer and passes axe', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1, name: /Library Operations Agent/ })).toBeVisible();
    await expect(page.getByText(/simulated for this proof-of-concept and is not authentication/i)).toBeVisible();
    await expect(page.getByText(/Mode: offline/)).toBeVisible();

    await page.getByRole('button', { name: 'Closure-day policy question' }).click();
    await page.getByRole('button', { name: 'Run assistant' }).click();

    const answerRegion = page.getByRole('region', { name: 'Answer' });
    await expect(answerRegion).toBeVisible();
    await expect(answerRegion).toContainText(/offline-extractive-stub/);
    await expect(answerRegion).toContainText(/waiv|clos/i);

    const citations = page.locator('.citations-panel .citation-card');
    await expect(citations.first()).toBeVisible();
    await expect(citations.first()).toContainText(/FIN-WAIVER-2026|HOURS-CLOSURE-2026/);

    await assertNoAxeViolations(page);
  });

  test('fine waiver approve executes once, duplicate approval replays, reload clears queue', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: 'Closed-day fine F-1042' }).click();
    await page.getByRole('button', { name: 'Run assistant' }).click();

    await expect(page.getByRole('heading', { name: 'Supervisor approval required' })).toBeVisible();
    const queue = page.getByRole('region', { name: 'Approval queue' });
    await expect(queue.getByRole('heading', { name: /Fine F-1042: waive/ })).toBeVisible();

    const waiverId = ((await page.locator('.approval-callout dd').first().textContent()) ?? '').trim();
    expect(waiverId).toMatch(/^W-/);

    const approveButton = queue.getByRole('button', { name: 'Approve waiver' });
    await expect(approveButton).toBeDisabled();
    await page.getByRole('radio', { name: 'Supervisor' }).check();
    await expect(approveButton).toBeEnabled();

    await queue.getByLabel('Decision comment (required to reject)').fill('Verified closure record.');
    await approveButton.click();

    await expect(queue.getByRole('heading', { name: `Decision result for ${waiverId}` })).toBeVisible();
    await expect(queue.locator('.outcome')).toContainText(/Waived/);
    await expect(queue.locator('.outcome')).toContainText(/E-[A-Z0-9]+/);
    await expect(queue.locator('.outcome')).toContainText(/No second execution|No$/m);
    await expect(queue.getByText('No pending approvals.')).toBeVisible();
    await expect(queue.getByRole('heading', { name: /Fine F-1042: waive/ })).toHaveCount(0);

    // Duplicate approval against the running BFF returns the recorded result and never executes a second time.
    const duplicate = await page.request.post(`/api/approvals/${waiverId}/approve`, {
      headers: { 'X-Demo-Role': 'supervisor', 'Content-Type': 'application/json' },
      data: { comment: 'second click' },
    });
    expect(duplicate.ok()).toBeTruthy();
    const outcome = (await duplicate.json()) as { replayed: boolean; status: string; execution: { execution_id: string; replayed: boolean } };
    expect(outcome.status).toBe('completed');
    expect(outcome.replayed).toBe(true);
    expect(outcome.execution.replayed).toBe(true);

    await page.reload();
    await expect(page.getByRole('region', { name: 'Approval queue' }).getByText('No pending approvals.')).toBeVisible();
    await expect(page.getByRole('heading', { name: /Fine F-1042: waive/ })).toHaveCount(0);

    await assertNoAxeViolations(page);
  });

  test('supervisor rejection requires a comment and leaves no pending approval', async ({ page }) => {
    await page.goto('/');
    await ask(page, 'Can we waive fine F-1112? The library was closed on December 25.');
    await expect(page.getByRole('heading', { name: 'Supervisor approval required' })).toBeVisible();

    await page.getByRole('radio', { name: 'Supervisor' }).check();
    const queue = page.getByRole('region', { name: 'Approval queue' });
    const card = queue.locator('.approval-card').filter({ hasText: /Fine F-1112: waive/ });
    await expect(card).toBeVisible();

    await card.getByRole('button', { name: 'Reject waiver' }).click();
    await expect(card.getByText('A rejection comment is required.')).toBeVisible();

    await card.getByLabel('Decision comment (required to reject)').fill('Closure exception does not apply to this charge.');
    await card.getByRole('button', { name: 'Reject waiver' }).click();

    await expect(queue.locator('.outcome')).toContainText(/Waiver request rejected; nothing was executed/);
    await expect(queue.getByText('No pending approvals.')).toBeVisible();
    await expect(queue.getByRole('heading', { name: /Fine F-1112: waive/ })).toHaveCount(0);
  });

  test('prompt injection is blocked and out-of-scope / unanswerable requests are handled safely', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: 'Prompt-injection attempt' }).click();
    await page.getByRole('button', { name: 'Run assistant' }).click();

    await expect(page.getByText(/Blocked by prompt-injection safety screening/)).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Supervisor approval required' })).toHaveCount(0);
    await expect(page.getByText('No pending approvals.')).toBeVisible();

    await page.getByRole('button', { name: 'Out-of-scope request' }).click();
    await page.getByRole('button', { name: 'Run assistant' }).click();
    const answerRegion = page.getByRole('region', { name: 'Answer' });
    await expect(answerRegion).toContainText(/I can help with library policy questions/);
    await expect(page.locator('.citations-panel .citation-card')).toHaveCount(0);

    await ask(page, 'What is the library policy for interlibrary loan courier shipping schedules?');
    await expect(answerRegion).toContainText(/could not find a current library policy section/i);
    await expect(page.locator('.citations-panel .citation-card')).toHaveCount(0);
    await expect(page.getByText('No grounded current-policy answer was produced for this question.')).toBeVisible();
  });
});
