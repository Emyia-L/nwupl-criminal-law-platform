import {signAs} from './accounts';
import { test, expect } from '@playwright/test';

test('教师按条号检索并校验引用，切换学生后隐藏待审结果', async ({ page }) => {
  await page.goto('/sources');
  await signAs(page,'teacher');
  await page.getByLabel('条号、罪名、文件名或问题').fill('刑法第264条');
  await page.getByRole('button',{name:'检索依据'}).click();
  const result = page.locator('article').filter({hasText:'CL264.s1'});
  await expect(result).toContainText('待审核');
  await result.getByRole('button',{name:'核对此处引用'}).click();
  const quote = await page.getByLabel('引用文字').inputValue();
  await page.getByLabel('待验证的论点').fill(quote);
  await page.getByRole('button',{name:'校验引用'}).click();
  await expect(page.getByRole('heading',{name:'引文匹配 · 支持原文复述'})).toBeVisible();
  await signAs(page,'student');
  await expect(page.getByText('CL264.s1', {exact:false})).toHaveCount(0);
  await page.getByLabel('条号、罪名、文件名或问题').fill('刑法第264条');
  await page.getByRole('button',{name:'检索依据'}).click();
  await expect(page.getByText('当前身份及筛选条件下没有匹配片段。')).toBeVisible();
});
