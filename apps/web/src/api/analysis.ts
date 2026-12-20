import type { Entry, Ref, Span } from './research';

export type Fact = {id:string; text:string; status:string; material_ids:string[]};
export type Passage = {id:string; title:string; locator:string; text:string};
export type Citation = {span_id:string; claim:string; existence:string; support:string};
export type Element = {name:string; state:string; explanation:string; fact_ids:string[]; citations:Citation[]};
export type Report = {ref:Ref; parent_version:number|null; facts:Fact[]; framework:string; engine:string; model_name:string;
  candidates:{crime_id:string; elements:Element[]; conclusion:string; counterarguments:string[]; general_part_checks:string[]}[];
  general_issues:Element[]; evidence:{entry:Entry; span:Span}[]; unresolved:string[]; assumptions:string[]; limits:string[];
  fact_changes:{id:string; before:Fact|null; after:Fact|null}[]; changes:string[]; reason:string; questions_answered:Record<string,string>};
export type View = {title:string; stage:string; engine:string; framework:string; facts:Fact[]; materials:Passage[]; candidate_ids:string[];
  questions:{id:string;prompt:string}[]; versions:number[]; message:string; result:Report|null;
  manifest:{case:Ref;prompt:Ref}; cursor:string; session:{session_id:string; revision:number; status:string}};
export const labels:Record<string,string> = {four_elements:'四要件',three_stages:'三阶层',local:'本地教学框架',model:'模型辅助',
  explicit:'原文明示',disputed:'存在争议',missing:'事实缺失',user_supplement:'人工补充',hypothesis:'分析假设',
  supported:'有支持线索',unsupported:'有反向线索',insufficient:'信息不足',verified:'原文已定位',unchecked:'待核对',invalid:'原文未匹配',
  supports:'支持',partial:'部分支持',completed:'已完成',waiting_input:'等待核对或补充',running:'运行中',cancelled:'已取消',failed:'运行失败',paused:'已暂停',
  CR01:'盗窃罪',CR02:'诈骗罪',CR03:'抢劫罪',CR04:'抢夺罪',CR05:'侵占罪',CR06:'职务侵占罪',CR07:'敲诈勒索罪',CR08:'故意毁坏财物罪',CR09:'故意杀人罪',CR10:'故意伤害罪',CR11:'过失致人死亡罪',CR12:'过失致人重伤罪',CR13:'非法拘禁罪',CR14:'绑架罪',CR15:'交通肇事罪',CR16:'危险驾驶罪',CR17:'放火罪',CR18:'以危险方法危害公共安全罪',CR19:'妨害公务罪',CR20:'袭警罪',CR21:'帮助信息网络犯罪活动罪',CR22:'掩饰、隐瞒犯罪所得、犯罪所得收益罪',CR23:'伪证罪',CR24:'窝藏、包庇罪',published:'已发布',pending_review:'待审核',draft:'草稿',approved:'已审核'};
export const label=(value:string)=>labels[value]||value;
