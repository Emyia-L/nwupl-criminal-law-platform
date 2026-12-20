# 刑法智析

## 账号与课堂

打开工作台后选择学生注册或教师注册。使用手机号或邮箱、姓名和至少 8 位密码注册。保存一次性恢复码后登录；历史用户名可继续登录。账号安全中可以重新签发恢复码。忘记密码时输入账号、恢复码和新密码，重置将注销已有会话，并生成新的恢复码。手机号及邮箱用于标识账号。验证码当前使用教学演示模式，直接显示演示码；实际短信和邮件投递尚未接入。账号角色在注册时确定。教师注册需要有效邀请码。退出会注销当前浏览器会话，登录会话最长 7 天。

教师首页可建班，复制课堂号发给学生，并按班发布任务、查看成员及提交、保存批注。学生首页可按课堂号入班，收到待交提示，提交文字作业并查看批注。已入班的学生可以看到该班既有任务。登录期间每 5 秒更新站内待办，课堂页面同步更新作业状态。教学内容管理仍为教师权限。

## 教学模块

M6、M7 程序已接入。教师可从[训练复盘](http://127.0.0.1:5173/reviews)回看证据、改分、分支重练和导出 Word，在[教师工作区](http://127.0.0.1:5173/admin)管理版本。第二版 24 个罪名、36 个教学案例中，8 个案例配备模拟法庭。第二版保留待审。参见 [M6、M7 代码与演示](docs/development/M6-M7-复盘与交付.md)。

M4 已实现案例分析（T020—T024）。打开[案例分析](http://127.0.0.1:5173/analysis)可核对事实、回应追问、查阅引文及比较修订版本。首版覆盖盗窃和诈骗，演示页默认使用本地教学框架。模型联调状态与复验方式见 [M4 代码导读](docs/development/M4-案例分析.md)。

M3 已完成。打开[罪名学习](http://127.0.0.1:5173/learn)体验知识卡、相近罪名对比、引导问答和随堂练习。首版课程由教师预览及审核，发布后学生可用，个人作答保存在[学习记录](http://127.0.0.1:5173/learning)。程序入口与复验见 [M3 代码导读](docs/development/M3-罪名学习.md)。

工作台已接入资料导入、原件回读、法源版本目录、精确与混合检索、引用校验。当前数据库迁移为 0012，共 42 张业务表。打开[法律检索](http://127.0.0.1:5173/sources)，使用教师账号登录后可以检索待审资料，学生可以导入个人笔记。功能、核心文件和复验命令见 [M2 实施说明](docs/development/M2-知识与检索.md)。

## 启动工作台

在当前工作目录，使用 Python 3.12、Node.js 22.12+、npm 和 uv：

```powershell
npm ci
npm run setup
npm run demo
```

打开 [教学工作台](http://127.0.0.1:5173) 或 [API文档](http://127.0.0.1:8000/docs)。Ctrl+C停止服务，本地数据库保留在var/postgres。setup生成本地随机数据库口令并保留已有配置，.env和数据库目录均不提交。

无需Docker即可启动本机开发数据库；也提供Docker Compose配置。完整说明与验收见 [T006启动文档](docs/development/T006-启动与验收.md)。本地开发数据库尚未启用pgvector。

demo 会自动迁移和导入。使用 npm run dev 单独启动服务时，可在另一个终端执行以下命令。

```powershell
npm run db:migrate
npm run db:seed
npm run db:check
```

重复导入会跳过未变内容；同版本冲突拒绝整次写入。导入不发布资料，完整规则见 [T007数据库与导入](docs/development/T007-数据库与种子导入.md)。

```powershell
npm run build
npm run test:e2e
uv run python -m tools.check_runtime
```

- [开发计划与进度](docs/开发计划.md)
- [T001 功能范围](docs/requirements/T001-范围与页面.md)
- [T002 数据与状态](docs/design/T002-数据与状态契约.md)
- [T003 兼容性记录](docs/design/T003-框架兼容性验证.md)
- [T004 案例与审核](docs/design/T004-首批案例与审核说明.md)
- [T005 API 与事件](docs/design/T005-API与事件契约.md)
- [T006 启动与验收](docs/development/T006-启动与验收.md)
- [T007 数据库与种子导入](docs/development/T007-数据库与种子导入.md)
- [逐步开发变更记录](docs/开发变更记录.md)
- [T008 模型适配与运行记录](docs/development/T008-模型适配与运行记录.md)
- [T009 会话与事件流](docs/development/T009-会话与事件流.md)
- [T010 身份与材料权限](docs/development/T010-身份与材料权限.md)

## 身份与资料读取

顶部显示当前账号及角色，可退出后登录另一账号。[教师工作区](http://127.0.0.1:5173/admin)支持教师预览、编辑草稿与审核发布；学生直接调用同一API仍被拒绝。[案例目录](http://127.0.0.1:5173/cases)仅显示已发布内容，当前种子仍待审核，因此目录为空。

```powershell
npm run db:migrate
npm run verify:access
```

该验证会注册本机测试账号，读取未发布种子，且不调用模型。角色私有材料按本人冻结训练的席位读取；教师不会默认获得全部角色笔记。完整规则见 [T010说明](docs/development/T010-身份与材料权限.md)。

## 会话通信自检

启动服务并执行 db:migrate、db:seed 后，打开 [会话通信自检](http://127.0.0.1:5173/dev/session-check)，可以提交两项测试输入、暂停继续、断开重连和刷新恢复。自检使用真实数据库和SSE，不生成法律结论、不调用模型。

```powershell
npm run verify:interaction
```

该命令验证真实HTTP/SSE。法律业务操作与开发自检接口分开，见 [T009说明](docs/development/T009-会话与事件流.md)。

## 共享模型接入

在本机 .env 中配置 LLM_API_KEY、LLM_BASE_URL、LLM_MODEL，然后重启 API。默认每次尝试超时40秒、不重试、直连服务；可选设置见 [.env.example](.env.example)。应用启动不会自动调用模型。

```powershell
npm run db:migrate
npm run verify:models
npm run verify:models -- --live
```

第一个验证使用离线 HTTP 模拟，第二个使用真实服务并产生少量调用。两者都执行真实框架并将脱敏运行记录写入 PostgreSQL，需先完成 db:seed。实现入口和限制见 [T008说明](docs/development/T008-模型适配与运行记录.md)。

## 本地验证

使用 Python 3.12 和 uv：

```powershell
uv sync --locked
uv run python -m tools.generate_contracts
uv run pytest -q
uv run python -m tools.smoke_frameworks
```

首批案例已在 content/seed；全部为未发布合成教学草稿。生成器会重写草稿，不用于覆盖以后人工审核发布的资料：

```powershell
uv run python -m tools.build_seed_content
```

## 真实模型验证

在shell中设置 LLM_API_KEY、LLM_BASE_URL、LLM_MODEL，不把密钥提交到仓库或粘贴进文档。兼容性脚本不自动加载.env；后端应用会加载根目录.env。示例配置不包含真实凭据。

```powershell
uv run python -m tools.smoke_frameworks --live
```

该命令会发出少量真实模型请求，验证两引擎的中文、工具调用、结构化输出及恢复机制。离线脚本使用明确标注的 ScriptedModel，仅证明框架机制，不能代替真实模型或法律内容质量验证。
