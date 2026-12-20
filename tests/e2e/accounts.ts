import {expect,type Page} from '@playwright/test';
import {randomUUID} from 'node:crypto';

const users=new WeakMap<Page,Map<string,string>>();
export async function signAs(page:Page,role:'student'|'teacher'){
  const accounts=users.get(page)??new Map<string,string>();
  users.set(page,accounts);
  const existing=accounts.get(role);
  const username=existing??'test-'+randomUUID(),password='browser-test-'+username;
  const response=await page.request.post('/api/v1/account/'+(existing?'login':'register'),{
    data:existing?{username,password}:{username,password,display_name:'浏览器测试',role}});
  expect(response.ok()).toBeTruthy();
  accounts.set(role,username);
  if(page.url()!=='about:blank')await page.reload();
}
