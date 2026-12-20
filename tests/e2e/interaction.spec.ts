import {signAs} from './accounts';
import { test, expect } from '@playwright/test';

test('会话自检：提交、断开、刷新恢复、暂停继续和完成', async ({ page }) => {
  await signAs(page,'student');
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/dev/session-check');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('会话通信自检');
  await page.getByRole('button', { name: '新建自检会话' }).click();
  await expect(page.getByTestId('session-status')).toHaveText('等待输入');
  const url = page.url();
  await page.getByRole('button', { name: '断开事件连接' }).click();
  await expect(page.getByTestId('stream-status')).toContainText('已断开');
  await page.getByRole('textbox', { name: '测试输入' }).fill('刷新后仍应保存的测试输入');
  await page.getByRole('button', { name: '提交输入' }).click();
  await expect(page.getByText('Q1：刷新后仍应保存的测试输入')).toBeVisible();
  await page.reload();
  await expect(page).toHaveURL(url);
  await expect(page.getByText('Q1：刷新后仍应保存的测试输入')).toBeVisible();
  await expect(page.getByRole('button', { name: '暂时无法补充' })).toBeEnabled();
  await page.getByRole('button', { name: /^暂\s*停$/ }).click();
  await expect(page.getByTestId('session-status')).toHaveText('已暂停');
  await expect(page.getByRole('button', { name: '暂时无法补充' })).toBeDisabled();
  await page.getByRole('button', { name: /^继\s*续$/ }).click();
  await expect(page.getByTestId('session-status')).toHaveText('等待输入');
  await page.getByRole('button', { name: '暂时无法补充' }).click();
  await expect(page.getByTestId('session-status')).toHaveText('已完成');
  await expect(page.getByTestId('event-history').locator('li')).toHaveCount(9);
  await page.screenshot({ path: 'var/screenshots/T009-session-desktop.png', fullPage: true });
  expect(errors).toEqual([]);
});

test('会话自检：移动端重连及取消', async ({ page }) => {
  await signAs(page,'student');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/dev/session-check');
  await page.getByRole('button', { name: '新建自检会话' }).click();
  await expect(page.getByTestId('session-status')).toHaveText('等待输入');
  await page.getByRole('button', { name: '断开事件连接' }).click();
  await page.getByRole('button', { name: '重新连接' }).click();
  await expect(page.getByTestId('stream-status')).toHaveText('已连接');
  await page.getByRole('button', { name: '取消会话' }).click();
  await expect(page.getByTestId('session-status')).toHaveText('已取消');
  await page.reload();
  await expect(page.getByTestId('session-status')).toHaveText('已取消');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await page.screenshot({ path: 'var/screenshots/T009-session-mobile.png', fullPage: true });
});
