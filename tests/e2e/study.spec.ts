import {signAs} from './accounts';
import { expect, test } from '@playwright/test';

test('知识卡、关系跳转、分层对比和恢复问答', async ({page})=>{
  await page.goto('/learn');
  await signAs(page,'teacher');
  await page.getByRole('link',{name:'盗窃罪',exact:true}).click();
  await expect(page.getByText('财物控制如何转移',{exact:true}).first()).toBeVisible();
  await page.getByText('进阶',{exact:true}).click();
  await page.getByRole('button',{name:'与诈骗罪对比'}).click();
  await expect(page.getByRole('table')).toContainText('控制变化');
  await page.getByRole('button',{name:'开始问答'}).click();
  await expect(page.getByRole('heading',{name:'提示 1 / 2'})).toBeVisible();
  await page.getByLabel('我的思考').fill('应核对实际控制。');
  await page.getByRole('button',{name:'下一条提示'}).click();
  await page.reload();
  await expect(page.getByRole('heading',{name:'提示 2 / 2'})).toBeVisible();
  await expect(page.getByText('我的思考　应核对实际控制。')).toBeVisible();
  await page.getByRole('button',{name:'揭示解释'}).click();
  await expect(page.getByRole('heading',{name:'已揭示解释'})).toBeVisible();
  await page.getByRole('navigation',{name:'知识关联'}).getByRole('link').click();
  await expect(page.getByRole('heading',{name:'认识与交付之间的联系'})).toBeVisible();
});

test('练习在提交后展示反馈，个人历史能回到固定课程版本', async ({page})=>{
  await page.goto('/learn/CR02?edition=1');
  await signAs(page,'teacher');
  await page.getByLabel('选择题目').selectOption('EX05');
  await expect(page.getByRole('heading',{name:'作答反馈'})).toHaveCount(0);
  await page.getByLabel('我的作答').fill('课堂回归样例');
  await page.getByRole('button',{name:'提交作答'}).click();
  await expect(page.getByRole('heading',{name:'作答反馈'})).toBeVisible();
  await expect(page.getByText('参考　CL266.s1')).toBeVisible();
  await page.getByRole('link',{name:'我的学习记录'}).click();
  await expect(page.getByRole('heading',{name:'学习记录'})).toBeVisible();
  await page.getByRole('link',{name:'返回对应知识点'}).first().click();
  await expect(page).toHaveURL(/edition=1&point=KP04/);
  await expect(page.getByRole('heading',{name:'条文与研究观点的作用'})).toBeVisible();
});
