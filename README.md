# 地质灾害隐患点管理系统

地质工程师、监测员和应急指挥员共同管理地质灾害隐患点巡查监测，记录变形数据和触发因素，核验预警等级后启动应急响应方案。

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
| 隐患点登记 | `hazard_point` | 隐患点 | 隐患点编号、灾害类型、地理位置 |
| 监测设备 | `monitor_device` | 仪器档案 | 设备编号、设备类型、安装位置 |
| 位移监测 | `displacement_data` | 位移数据 | 关联设备、水平位移、垂直位移 |
| 降雨记录 | `rainfall_record` | 降雨数据 | 监测站点、小时雨量、日累计雨量 |
| 巡查路线 | `patrol_route` | 巡查方案 | 路线名称、途经隐患点、巡查周期 |
| 现场检查 | `site_inspect` | 检查记录 | 检查隐患点、检查项目、检查结果 |
| 应急方案 | `emergency_plan` | 应急预案 | 方案名称、适用灾种、响应级别 |
| 疏散演练 | `evacuation_drill` | 演练记录 | 演练方案、演练区域、参与人数 |
| 预警发布 | `early_warning` | 预警信息 | 预警编号、隐患点、预警等级 |
| 避让搬迁 | `relocate_record` | 搬迁档案 | 隐患点、受威胁户数、受威胁人数 |
| 地质调查 | `geology_survey` | 调查报告 | 调查区域、地层岩性、构造特征 |
| 专家评审 | `expert_review` | 评审意见 | 评审项目、评审专家、评审意见 |
| 工程治理 | `engineering_treat` | 治理工程 | 关联隐患点、工程类型、承建单位 |
| 资金拨付 | `fund_allocate` | 资金台账 | 项目名称、资金来源、申请金额 |
| 无人机巡查 | `drone_survey` | 航拍任务 | 任务区域、飞行路线、拍摄分辨率、架次编号 |
| 影像片段 | `flight_segment` | 影像片段 | 片段编号、架次编号、覆盖区、资格状态 |
| 现场取证移交 | `handover_slip` | 移交单 | 移交单号、待签号、附件清单、缺片清单 |
| 卫星InSAR | `satellite_insar` | 形变分析 | 分析区域、数据源、形变速率 |
| 科普宣传 | `public_education` | 宣传活动 | 活动主题、宣传形式、受众群体 |
| 值班安排 | `duty_schedule` | 值班记录 | 值班人员、值班时段、值班区域 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
- 跨模块办理（移交单 + 影像片段 + 现场检查）用 `store.edit_many()` 一次提交，
  避免出现“签字已落、采用结果没写回”的半截状态。

## 现场取证移交

无人机影像按“架次 + 覆盖区”拆成片段，同一架次可以有多个覆盖区
（`DR-229` 分 A 区与 B 区，各段独立核准、独立签结）。

- **片段资格**：无人机席按覆盖区核准；迟到移交带回坏帧报告时只调低对应区段
  （`DR-229-B1` 资格调低），同架次其他区段（`DR-229-B2`）保持有效。
- **现场签结**：`site_inspect` 的「现场签认」动作用现场取证移交单（FL-610 /
  FL-611）对本点**当前班次**签结，必须指定待签号。只认已补核的有效区段；
  未核画面（`DR-229-B3`）留补核，资格受限区段先补采，未核/受限片段不得计入采用。
- **不能替补**：片段必须与移交单同一架次、同一覆盖区；同点另一侧的另一架次
  （`DR-227-X`）即使画面同名也不能替补 FL-611 的缺片。
- **一区段一份结论**：同一个有效区段不能签成两份当班结论；本点本班次签结后，
  其他待签页面的待签号立即作废，恢复页面也不能再抢先签一份。
- **冻结实际结果**：已签结的检查保留实际所用片段和采集时间；处理报告与签字冲突时
  服务端按实际采用结果写回（返回 `detail` 里的 `实际采用片段`），补图/补核只对后续办理生效。
- **原附件可查**：签收时留存附件快照，之后补图不改写原附件；移交单和检查的附件列表
  每条都带 `架次#片段（移交单）` 引用，可定位到关联架次。
- **缺片待核**：未采用的片段始终在 `缺片清单` / `missing` 里，现场人员可接着核查。

现场取证查询端点：

```text
GET /api/evidence/handovers             # 全部移交单的待签号、缺片与签结结果
GET /api/evidence/handover/{移交单号}   # 移交单附件、补图、缺片、签结结果
GET /api/evidence/inspection/{检查id}  # 检查附件列表（实际采用 / 未核画面）
GET /api/evidence/sortie/{架次编号}    # 同架次各覆盖区的移交单、片段与缺片
```

动作接口的 `values` 里可以带 `移交单号`、`片段编号`、`待签号`、`现场结论` 等；
`remark` 会作为处理报告的兜底文本，服务端从里面提取编号。签结失败时
`detail` 会带上 `实际签结人`、`实际采用片段`、`实际采集时间`，前端据此提示。

`docs/现场取证移交单-FL-611.md` 是本次 DR-229 / FL-611 的纸质移交单样例，
列出了缺片清单、最终签结人和上一批已签影像范围。
