import {signAs} from './accounts';
import { test, expect, type Page } from '@playwright/test';

test('教师预览与切换回学生后移除私有内容，直接API仍拒绝', async ({ page, request }) => {
  await signAs(page,'student');
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/admin');
  await expect(page.getByText('没有找到这个页面')).toBeVisible();
  expect((await page.request.get('/api/v1/admin/content/C001.guide')).status()).toBe(403);
  await signAs(page, 'teacher');
  await expect(page.getByText('教师资料预览')).toBeVisible();
  const guide = page.locator('.content-list .ant-card').filter({ hasText: 'C001.guide' });
  await guide.getByRole('button', { name: '预览资料' }).click();
  await expect(page.getByRole('heading', { name: '可接受分析路径' })).toBeVisible();
  await page.screenshot({ path: 'var/screenshots/T010-teacher-preview.png', fullPage: true });
  await signAs(page, 'student');
  await expect(page.getByText('没有找到这个页面')).toBeVisible();
  await expect(page.getByRole('heading', { name: '可接受分析路径' })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('未发布案例不对学生开放，移动端身份选择可用', async ({ page, request }) => {
  await signAs(page,'student');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/cases');
  await expect(page.getByText('暂无已发布案例')).toBeVisible();
  expect((await page.request.get('/api/v1/cases/C001/versions/1')).status()).toBe(404);
  await signAs(page, 'teacher');
  await page.goto('/admin');
  await expect(page.getByText('教师资料预览')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await page.screenshot({ path: 'var/screenshots/T010-mobile-identity.png', fullPage: true });
});

test('全局身份切换不会展示另一个身份的已保存会话输入', async ({ page }) => {
  await signAs(page,'student');
  await page.goto('/dev/session-check');
  await page.getByRole('button', { name: '新建自检会话' }).click();
  await expect(page.getByTestId('session-status')).toHaveText('等待输入');
  await page.getByRole('textbox', { name: '测试输入' }).fill('仅此学生可见的已保存输入');
  await page.getByRole('button', { name: '提交输入' }).click();
  await expect(page.getByText('Q1：仅此学生可见的已保存输入')).toBeVisible();
  await signAs(page, 'teacher');
  await expect(page.getByText('会话不存在或无权访问。')).toBeVisible();
  await expect(page.getByText('Q1：仅此学生可见的已保存输入')).toHaveCount(0);
  await signAs(page, 'student');
  await expect(page.getByText('Q1：仅此学生可见的已保存输入')).toBeVisible();
});
