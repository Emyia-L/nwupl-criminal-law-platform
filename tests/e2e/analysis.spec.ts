import {signAs} from './accounts';
import {expect,test} from '@playwright/test';

test('新案追问、引文原文、版本修订与历史回读',async({page})=>{
  await page.goto('/analysis');
  await signAs(page,'teacher');
  await page.getByLabel('案情文字').fill('甲拿走手机。乙否认同意。金额不详。');
  await page.getByRole('button',{name:'开始分析'}).click();
  await page.getByRole('button',{name:'确认事实'}).click();
  await page.getByRole('button',{name:'暂时无法补充'}).click();
  await expect(page.getByText('分析报告 v1',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:/依据 CL264/}).first().click();
  await expect(page.getByRole('dialog')).toContainText('第二百六十四条');
  await page.keyboard.press('Escape');
  await page.getByLabel('F1 内容',{exact:true}).fill('乙同意赠与手机。');
  await page.getByLabel('修订理由').fill('补充财物取得原因');
  await page.getByRole('button',{name:'保存修订并分析'}).click();
  await expect(page.getByText('分析报告 v2',{exact:true})).toBeVisible();
  await page.getByRole('link',{name:'报告 v1',exact:true}).click();
  await page.reload();
  await expect(page.getByText('分析报告 v1',{exact:true})).toBeVisible();
  await expect(page.getByText('本版事实表',{exact:true})).toBeVisible();
  await expect(page.getByText('乙同意赠与手机。',{exact:true})).toHaveCount(0);
});
