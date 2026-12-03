# 实验记录协作台

实验室人员协同管理实验方案、试剂配制批次和观测记录，按项目归属核对实验结论。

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
| 实验项目 | `project` | 实验项目 | 项目名称、立项日期、研究目标 |
| 实验方案 | `protocol` | 实验方案 | 方案编号、方案版本、适用范围 |
| 试剂配制 | `reagent` | 试剂配制 | 试剂名称、配制日期、批次编号 |
| 样本登记 | `sample` | 样本 | 样本编号、样本类型、采集日期 |
| 观测记录 | `observation` | 观测记录 | 观测时间、观测指标、测量数值 |
| 仪器校准 | `instrument` | 仪器校准 | 仪器名称、校准日期、校准结果 |
| 实验结论 | `conclusion` | 实验结论 | 结论编号、关联方案、结论摘要 |
| 偏差记录 | `deviation` | 偏差记录 | 偏差描述、发现时间、影响评估 |
| 温控日志 | `temperature` | 温控日志 | 记录时间、设定温度、实际温度 |
| 耗材领用 | `consumable` | 耗材领用 | 耗材名称、领用数量、领用日期 |
| 标本制作 | `specimen` | 标本制作 | 标本编号、来源样本、制作方法 |
| 培养监测 | `culture` | 培养监测 | 培养基批号、接种日期、生长状态 |
| 灭菌记录 | `sterilization` | 灭菌记录 | 灭菌方法、灭菌温度、持续时间 |
| 溶液标定 | `solution` | 溶液标定 | 溶液名称、标定日期、标定浓度 |
| 检测方法 | `method` | 检测方法 | 方法编号、方法来源、适用范围 |
| 方法验证 | `validation` | 方法验证 | 验证方法、验证参数、回收率值 |
| 废液处理 | `waste` | 废液处理 | 废液类型、产生日期、处理方式 |
| 安全巡检 | `safety` | 安全巡检 | 巡检日期、巡检区域、隐患描述 |
| 标准物质 | `reference` | 标准物质 | 物质名称、证书编号、定值日期 |
| 同行评审 | `review` | 同行评审 | 评审编号、评审意见、评审日期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 评审资料包与签收

同行评审除了导出清单，还可从选定稿件生成一套可供实验结论签收的交付文件。

- 数据：资料包与签收回执单独存表（`review_packet`、`review_receipt`），按送审批次
  （`送审批次`）与评审意见（`opinion_ids`）冻结成快照；签收时再复制一份并计算校验码。
- 打包：`POST /api/review-packet`（`submission`、`manuscript`、`opinion_ids`）。
  所选意见必须属于同一送审批次、同一稿件；任一意见正文缺失或已撤回则整包拒绝。
  生成后 `GET /api/review-packet/{id}` 返回按清册签号核对正文/落款/编号的目录，
  `GET /api/review-packet/{id}/download?sign_no=&page=` 下载可签收的交付文件。
- 签收：`POST /api/review-receipt/packets/{packet_id}`（`action`、`received`）。
  按清册签号逐项核对实际领到的正文、落款和编号；缺正文只记「部分接收」，
  不会记成完整接收。`action=退件` 记退件并保留原稿处置与补件状态。
- 回执：`GET /api/review-receipt/{id}` / `GET /api/review-receipt/{id}/download`
  凭旧回执取封存材料，内容取回执快照，不受之后再更正或撤回影响；
  `POST /api/review-receipt/{id}/actions`（`补件`/`退件`）在原回执上合并补件。
- 结论：`GET /api/conclusion/pending-conclusions` 为实验结论待审清单，
  同步资料包状态、回执、欠正文、原稿处置与补件状态。资料包被撤回、意见被撤回
  （`invalidated_by`）或资料未完整签收时，结论审核会被拒绝。
- 并发：打包、签收、撤回都在 `store.edit_many` 的同一事务里读写多个模块，
  资料包与结论清单不会出现半截状态。
