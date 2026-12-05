# 合同审查台

本地NLP模型根据合同条款段落判断风险级别与缺失条款，展示判断依据并将模糊条款交给人工复核。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 合同登记 | `contract` | 合同 | 合同编号、合同名称、签约主体 |
| 条款抽取 | `clause` | 条款 | 条款编号、条款内容、条款分类 |
| 风险模型 | `risk_model` | 风险模型 | 模型版本、训练样本、准确率值 |
| 风险评估 | `risk_result` | 风险评估 | 评估编号、条款编号、风险等级 |
| 人工复核 | `review` | 人工复核 | 复核编号、原评估结果、复核意见 |
| 条款模板 | `template` | 条款模板 | 模板名称、条款分类、标准表述 |
| 缺失条款 | `gap` | 缺失条款 | 合同编号、缺失类型、影响程度 |
| 签约主体 | `party` | 签约主体 | 主体名称、信用等级、历史纠纷 |
| 期限管理 | `deadline` | 期限 | 期限编号、起算日期、截止日期 |
| 修订记录 | `amendment` | 修订记录 | 修订编号、修订内容、修订原因 |
| 关键词库 | `keyword` | 关键词 | 关键词、风险权重、匹配模式 |
| 训练样本 | `train_data` | 训练样本 | 样本编号、条款原文、标注结果 |
| 版本比对 | `compare` | 版本比对 | 比对编号、源版本号、目标版本 |
| 法规库 | `statute` | 法规 | 法规编号、法规名称、发布单位 |
| 纠错反馈 | `feedback` | 纠错 | 纠错编号、原预测项、正确结果 |
| 义务矩阵 | `obligation` | 义务矩阵 | 义务编号、责任主体、义务内容 |
| 违约金条款 | `penalty` | 违约金 | 条款编号、触发条件、计算方式 |
| 历史合同 | `history` | 历史合同 | 合同编号、合同摘要、履行状态 |
| 批量审核 | `batch` | 批量审核 | 批次编号、合同数量、审核进度 |
| 审核报告 | `report` | 审核报告 | 报告编号、合同编号、风险汇总 |

## 复核凭据与报告签发（本次修复/增强）

人工复核与审核报告不再是纯状态字段流转，而是围绕**不可变签字凭据**和**报告采用依据**建立核对链：

- 人工复核登记时可填写 `意见方`（甲/乙）、`风险等级`（当时等级）、`证据材料`。
- 执行「复核确认」会冻结一份签字凭据（`凭据编号` 如 `CR0004-V1`，含意见、结论、等级、证据、签字人、时间），追加到该复核的 `signatures` 历史。
- **已签保护**：复核处于「已确认」时，普通「提交确认」及其重送只记录送达轨迹，状态与原凭据不变；「已撤回」之后到达的旧提交重送同样被忽略，不会生成待签意见。
- **合法撤回**：「撤回记录」把当前有效凭据标记为 `已撤回`（记录撤回时间/原因），旧凭据与全部轨迹保留可回查；通过 `POST /api/review/{id}/correct` 补充新证据/更正意见后再「复核确认」，生成新版本凭据（如 `CR0004-V2`）。
- 报告草稿通过 `POST /api/report/{id}/adopt` 把每条意见绑定到**具体凭据编号**；`POST /api/report/{id}/verify` 与 `GET /api/report/{id}/credential-check` 用绑定凭据回查复核实际签字（存在性、撤回状态、意见/等级快照一致性）。
- `POST /api/report/{id}/reopen` 可整份草稿重开复核：所有采用项（含未受影响的乙）变为「需重新核对」，须用 `/recheck` 或再次 `/adopt`/`/verify` 在同一报告留痕后才能签发。
- 签发走 `POST /api/report/{id}/issue`（或通用动作 `报告确认`）：任一采用凭据已撤回/不一致、或重开轮次未重新核对，即返回 `ok:false` 并阻止签发；通过后生成不可变签发版本（`issuances`，编号如 `BG0007-V1`），快照中每条引用都带凭据编号、当时等级、当时意见与核对记录。此后复核撤回/重签都不会改写已签发版本。
- 只引用未受影响意见（如乙）的独立报告，在甲撤回/重办期间始终可以正常核对与签发。

工作台前端在「人工复核」页提供签字凭据回查与「补充证据并重签」面板，在「审核报告」页提供采用凭据、逐项核对、整份重开、签发与签发版本回查面板（带 `data-testid`，可直接用于验收）。

### 验收剧本与测试

- 端到端 HTTP 走查（50 项断言，覆盖任务描述的完整甲乙剧本与两条续办分支）：

```bash
cd backend
WORKBENCH_DB=/tmp/accept.sqlite3 .venv/bin/uvicorn app.main:app --port 8000 &
.venv/bin/python scripts/acceptance_scenario.py --base-url http://127.0.0.1:8000
```

- 领域服务层场景测试：`cd backend && .venv/bin/pytest tests/test_review_report_flow.py -v`
- 全量后端测试：`cd backend && .venv/bin/pytest tests/ -q`
- 前端类型检查与构建：`cd frontend && npm run typecheck && npm run build`

新增/扩展接口（均在统一 `{ ok, message, entry }` 契约下）：

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/api/review/{id}/credentials` | 回查全部签字版本、提交/重送与更正轨迹 |
| POST | `/api/review/{id}/correct` | 补充新证据/更正意见，重新打开待签 |
| GET | `/api/report/{id}/credential-check` | 只读核对报告采用凭据与实际签字 |
| POST | `/api/report/{id}/adopt` | 采用/续办更新一份复核凭据（`review_id`/`复核编号`/`意见方` 定位，可带 `凭据编号`） |
| POST | `/api/report/{id}/verify` | 全量核对并留痕（续办核对） |
| POST | `/api/report/{id}/recheck` | 重开后对单个采用项重新核对 |
| POST | `/api/report/{id}/reopen` | 整份草稿重开复核 |
| POST | `/api/report/{id}/issue` | 按采用凭据核对后签发 |
| PUT | `/api/{module}/{id}` | 通用登记字段更新 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
