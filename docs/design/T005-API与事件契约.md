# T005：API、SSE 和错误契约

日期：2026-12-09；版本0.1.0；[OpenAPI 3.1](../../contracts/generated/openapi.json)为机器可读契约，[DTO](../../contracts/api.py)为字段来源。

当前已定义35个业务操作并通过 OpenAPI 校验。T006已搭建健康与系统元数据服务，35个业务操作尚未实现。T003 的真实调用结果见独立记录，不把规格校验当作真实模型或接口集成通过。

截至T010，上述35个领域操作中已有5个只读操作实现：案例列表/详情、训练包安全摘要、教师资料列表/详情；生成的设计契约以x-implementation-state标注。另增加身份与席位材料读取补充接口，见 [T010说明](../development/T010-身份与材料权限.md)。当前案例和教师列表全量返回next_cursor=null，不接收分页游标；教师详情增加可选kind/version查询。

T009补充：共享会话通信已通过独立开发自检接口实现，包含5个操作和可操作页面，不计入上述35个领域业务操作。复用原有输入与可见事件DTO，实施与实际验收见 [T009说明](../development/T009-会话与事件流.md)。分析和庭审业务路径待对应领域流程接入后开放。

## 1. 通用规则

本地基址 `/api/v1`。JSON 使用 snake_case，内容标识稳定字符串，运行标识 UUID。列表游标不透明；每个用户只能看到被授权对象。

本地身份暂定 `X-Demo-User`，服务端按预配置用户表映射学生或教师；不能直接接受客户端发来的 teacher=true、owner_id 或 Agent 内部身份。生产认证后置，但本地后端权限检查本期必须实现。

有副作用请求要求 Idempotency-Key。同一操作者、操作和键，规范化请求体一致时返回原结果；不同请求体为409。重放检查在 revision 检查前进行，避免已成功提交因旧 revision 被误拒绝。幂等记录在会话有效期内保留。

expected_revision 实现乐观并发；Agent 和学生动作还检查 generation。暂停、取消或重试时改变 generation，在途旧结果失效。鉴权和状态检查必须在正式写入前复核；数据库提交和事件追加保持同一事务边界。

## 2. 资源与关键操作

| 资源 | 关键路径 | 语义与权限 |
| --- | --- | --- |
| 教学 | GET /catalog、GET /crimes/{crime_id}、POST /study、POST /comparisons | 已发布知识、分层解释和对比；教师答案按揭示状态控制 |
| 练习 | POST /exercises/attempts | 提交后反馈，保存本次内容版本 |
| 案例 | GET /cases、GET /cases/{case_id}/versions/{version} | 返回公开 DTO，不包含角色卡或 TeacherGuide |
| 法源 | POST /sources/search、GET /sources/{source_id}/versions/{version} | 精确或自然语言检索；稳定版本与定位，不凭模型补写原文 |
| 上传 | POST /uploads、GET /uploads/{upload_id} | multipart 文件，异步处理；不支持类型明确说明；文件属于上传者 |
| 分析 | POST /analyses、GET /analyses/{session_id} | 启动返回202及 session_id；快照返回状态和可见结果 |
| 分析输入 | POST /analyses/{session_id}/inputs、/revisions、/control | 回答或cannot_answer；事实修订创建新分析版本；取消和重试遵守状态 |
| 庭审包 | POST /trial-packages、GET /trial-packages/{package_id}/versions/{version} | 选择材料和分析版本，返回安全摘要；私有卡不直接出现在学生响应 |
| 法庭 | POST /trials、GET /trials/{session_id} | 包已发布才可启动；学生席位固定，私有状态不直接序列化 |
| 法庭动作 | POST /trials/{session_id}/actions | 学生仅操作接管席位；role、发言权、引用、revision、generation均检查 |
| 控制与分支 | POST /trials/{session_id}/control、/forks | 教师暂停/继续；所有者取消/失败重试；分支仅用有权检查点，产生新会话 |
| 评价 | GET /evaluations/{evaluation_id}、POST /evaluations/{evaluation_id}/corrections | 学生读本人反馈；教师追加修订，不覆盖原评 |
| 学习 | GET /learning | 仅本人活动和复习建议；不从一次失误推断永久能力 |
| 内容后台 | GET/POST /admin/content、GET/PUT /admin/content/{content_id}、POST /admin/content/{content_id}/publish | 教师权限；草稿更新与发布分开，发布验证真实审核与全部依赖 |
| 导出 | POST /exports、GET /exports/{export_id} | 仅导出当前身份有权内容；下载链接绑定权限与有效期 |

控制语义：教师对训练暂停或继续；所有者可取消或对明确可重试错误重试。分析中的用户补充走 inputs，不通过任意 continue 绕过待答问题。重复continue或已完成任务的新动作返回409；取消可按同一幂等键重复获取原结果。

创建草稿必须强制 draft/pending_review，不信任请求内的发布标识和审核署名。发布者身份从服务端获得；涉及源资料待核验或教师审核未完成的内容不能发布。新内容只影响新任务。

## 3. SSE

GET `/analyses/{session_id}/events`、`/trials/{session_id}/events`。响应类型 text/event-stream，普通用户仅接收 VisibleEvent。HTTP 提交用户操作，SSE 不承担提交命令。

事件名包括 status.changed、input.required、action.accepted、stage.changed、analysis.updated、evaluation.ready、run.failed、run.completed。事件 ID 是服务端生成的不透明可见流游标，绑定会话、用户和权限版本；不直接暴露私有事件序号。

```text
id: opaque-visible-cursor
event: input.required
data: {"event_id":"00000000-0000-0000-0000-000000000001","session_id":"00000000-0000-0000-0000-000000000002","cursor":"opaque-visible-cursor","event":"input.required","revision":3,"stage":"debate","action":null,"message":"轮到辩方，请提交观点。"}

```

客户端用 Last-Event-ID 恢复，只回放该身份允许的事件；不能因为重连重放而再次执行动作。游标过期返回410，客户端重新获取快照与新游标。心跳用注释帧，不作为业务事件。私有上下文、提示词、隐藏推理、原始模型日志和密钥不得进入流。

断开 SSE 不取消任务。waiting_input 在服务端持久保存，用户重新打开仍能提交；暂停则保留原等待状态。会话无权访问返回404或403，不能先建立流再检查权限。

## 4. 错误与重试

统一结构包含 request_id、code、message、retryable。message 面向用户，不包含原始供应商认证载荷、完整私有输入或堆栈。

| HTTP | code | 前端处理 |
| --- | --- | --- |
| 401 | UNAUTHENTICATED | 配置或恢复演示身份 |
| 403 | FORBIDDEN | 不自动切换角色，提示无权操作 |
| 404 | NOT_FOUND | 对象不存在或不向该身份披露 |
| 409 | VERSION_CONFLICT、INVALID_STATE、IDEMPOTENCY_CONFLICT、CONTENT_NOT_PUBLISHED | 刷新快照或纠正操作，不盲目重试 |
| 422 | VALIDATION_ERROR、UNKNOWN_REFERENCE | 定位字段或引用问题 |
| 503 | MODEL_UNAVAILABLE | 保留会话；仅当可重试时提供入口 |
| 410 | EVENT_CURSOR_EXPIRED | 重新读取快照和可见历史 |
| 500 | INTERNAL_ERROR | 显示通用失败说明和request_id，不展示内部异常 |

模型拒绝权限、名称无效等不应循环重试；网络暂时错误可有限重试。取消后到达的模型内容不变成正式结果。

## M2 运行接口补充

T015 已实现原设计中的法源版本读取、检索、文件导入和导入状态查询。导入请求使用 multipart 和 Idempotency-Key，返回 202 及本次实际解析状态。检索支持 mode、案发日期、地域、固定版本和结果上限。另有可见目录、完整片段、本人原件目录、原件下载与引用核对。全部运行签名与响应以 /openapi.json 为准。[M2 程序说明](../development/M2-知识与检索.md)

## M3 运行接口补充

T019 已接入目录、罪名详情、对比、学习问答、练习提交与学习记录。原设计的 35 个领域操作现已实现 15 项。附加接口支持查看本人问答进度、推进提示、教师审阅与按版本发布。对比为只读操作；问答和正式作答通过 Idempotency-Key 支持安全重放。详见 [课程接口与代码](../development/M3-罪名学习.md)。

## 5. 验证与后续开发

M4 已实现分析创建、快照、回答问题、修订事实、控制与事件流。原 35 个领域操作中已有 21 个接入运行服务。指定 `version` 可读取当次定稿，额外的案例选择和本人会话目录供页面恢复使用。分析创建支持案例、文字或本人已解析的文件。控制操作包含暂停、继续、取消、重试与显式切换本地引擎。[M4 实现与接口](../development/M4-案例分析.md)

执行 `uv run python -m tools.generate_contracts` 再生并校验 OpenAPI；`uv run pytest -q` 检查结构、公开响应类型可达性及守卫。

这些检查不等同 HTTP集成测试。T006/T009 实现服务后，应验证401/403/409/410/422、幂等重放、SSE恢复、权限过滤和迟到结果；T010 负责实际认证与对象授权，T026负责阶段控制，T037负责导出过滤。

## M6、M7 运行接口

在运行时 API 文档中，按会话查看 `/trials/{id}/review`，提交 `/trials/{id}/evaluate` 生成初评，使用 `/evaluations/{id}/corrections` 留存教师修订。指定有效检查点提交 `/trials/{id}/forks` 开始分支。创建 `/exports` 后按回执的 download_url 下载 Word 二进制文件或 JSON。接口统一使用 /api/v1 前缀。教师草稿、课程版与发布操作见 [交付说明](../development/M6-M7-复盘与交付.md)。
