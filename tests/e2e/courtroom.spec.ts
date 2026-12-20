import {signAs} from './accounts';
import {expect,test} from '@playwright/test';

test('教师预演冻结训练包，接管辩方，刷新后继续庭审',async({page})=>{
  test.setTimeout(90000);
  await page.goto('/courtroom');
  await signAs(page,'teacher');
  await expect(page.getByRole('img',{name:/法庭内景/})).toBeVisible();
  await page.getByLabel('参与模式').click();
  await page.locator('.ant-select-dropdown').getByText('接管辩方',{exact:true}).click();
  await page.getByText('已核对本次预演脚本和材料范围').click();
  await page.getByRole('button',{name:'开始庭审'}).click();
  await expect(page.getByText('我的席位备课',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'暂停',exact:true}).click();
  await expect(page.getByRole('button',{name:'推进一个席位'})).toHaveCount(0);
  await page.reload();
  await page.getByRole('button',{name:'继续',exact:true}).click();
  await page.getByText('自动推进 AI 席位').click();
  for(let i=0;i<4;i++){
    await page.getByLabel('席位发言').fill('第'+i+'次辩方意见：请核对取得原因。');
    await page.getByRole('button',{name:'提交发言'}).click();
    await expect(page.getByRole('log').getByText('第'+i+'次辩方意见：请核对取得原因。',{exact:false})).toBeVisible();
    await expect(page.getByLabel('席位发言')).toHaveCount(0);
  }
  await expect(page.getByText(/已结束 · 本地脚本/)).toBeVisible();
  await expect(page.getByText('争点跟踪',{exact:true})).toBeVisible();
  await page.getByRole('link',{name:'查看复盘与重练'}).click();
  await page.getByRole('button',{name:'生成规则初评'}).click();
  await expect(page.getByText('评价 v1 · 规则初评')).toBeVisible();
  const download=page.waitForEvent('download');
  await page.getByRole('button',{name:'导出 Word'}).click();
  expect((await download).suggestedFilename()).toMatch(/\.docx$/);
  await page.getByRole('button',{name:'从此轮后重练'}).first().click();
  await expect(page.getByRole('button',{name:'推进一个席位'})).toBeVisible();
});
