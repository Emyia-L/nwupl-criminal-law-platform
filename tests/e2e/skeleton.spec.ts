import {signAs} from './accounts';
import { test, expect } from '@playwright/test';

test('首页连接真实API和PostgreSQL，模块入口与深层刷新可用', async ({ page, request }) => {
  await signAs(page,'student');
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  const response = await request.get('/api/v1/health/ready');
  expect(response.status()).toBe(200);
  const database = await response.json();
  expect(database.status).toBe('ok');
  expect(database.server_version).toBeTruthy();
  await page.goto('/workspace');
  await expect(page.getByRole('heading', { level: 1 })).toContainText('从理解罪名');
  await expect(page.getByTestId('api-status')).toContainText('已连接');
  await expect(page.getByTestId('db-status')).toContainText('已连接');
  await expect(page.getByRole('region', { name: '核心功能' }).getByText('待接入')).toHaveCount(0);
  await page.getByRole('navigation', { name: '主要导航' }).getByRole('link', { name: '模拟法庭' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('模拟法庭');
  await expect(page.getByText('准备庭审',{exact:true})).toBeVisible();
  await page.goto('/analysis/example-session');
  await page.reload();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('案例分析');
  expect(errors).toEqual([]);
});

test('移动端布局、导航及未知地址有明确反馈', async ({ page }) => {
  await signAs(page,'student');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/workspace');
  await expect(page.getByTestId('db-status')).toContainText('已连接');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await page.getByRole('navigation', { name: '主要导航' }).getByRole('link', { name: '罪名学习' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('罪名学习');
  await page.goto('/does-not-exist');
  await expect(page.getByText('没有找到这个页面')).toBeVisible();
});
