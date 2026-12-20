import {test,expect,type Page} from '@playwright/test';
import {randomUUID} from 'node:crypto';

test('教师建班派发、学生入班提交、教师批注回到学生端',async({page,browser})=>{
 test.setTimeout(75000);
 const student=await browser.newPage({baseURL:'http://127.0.0.1:'+ (process.env.WEB_PORT||5173)});
 const names={teacher:randomUUID()+'@teacher.test',student:randomUUID()+'@student.test'};
 async function register(p:Page,role:'teacher'|'student'){
  await p.goto('/');await p.getByRole('button',{name:'立即注册'}).click();await p.getByText(role==='teacher'?'教师注册':'学生注册',{exact:true}).click();
  await p.getByLabel('手机号或邮箱地址').fill(names[role]);await p.getByLabel('姓名').fill(role==='teacher'?'教师甲':'学生乙');
  await p.getByLabel('密码',{exact:true}).fill('Browser-example!');await p.getByRole('button',{name:'注册账号'}).click();
  await p.getByText('已保存，去登录').click();await p.getByLabel('密码',{exact:true}).fill('Browser-example!');await p.getByRole('button',{name:'登录',exact:true}).click();
 }
 try{
  await register(page,'teacher');await page.getByLabel('新课堂名称').fill('证据分析课');await page.getByRole('button',{name:'创建课堂'}).click();
  const code=await page.getByText(/课堂号 /).locator('strong').innerText();
  await register(student,'student');await student.getByLabel('课堂号').fill(code);await student.getByRole('button',{name:'加入课堂'}).click();
  await page.getByLabel('任务标题').fill('材料分析');await page.getByLabel('任务要求').fill('列出待查事实');await page.getByRole('button',{name:'发布任务'}).click();
  await student.getByLabel('我的作答').fill('需进一步核对证人陈述');await student.getByRole('button',{name:'提交作业'}).click();
  await expect(page.getByText('需进一步核对证人陈述')).toBeVisible({timeout:12000});
  await page.getByLabel('教师批注').fill('请附材料编号');await page.getByRole('button',{name:'保存批注'}).click();
  await expect(student.getByText('教师批注 · 请附材料编号')).toBeVisible({timeout:12000});
  await student.getByRole('button',{name:'退出登录'}).click();await student.getByLabel('手机号或邮箱地址').fill(names.student);
  await student.getByLabel('密码',{exact:true}).fill('Browser-example!');await student.getByRole('button',{name:'登录',exact:true}).click();
  await expect(student.getByText('教师批注 · 请附材料编号')).toBeVisible();
 }finally{await student.close();}
});
