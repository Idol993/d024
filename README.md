# 医院高值耗材管理系统版本发布与智能回滚自动化平台

## 系统概述

本平台是专为医院高值耗材管理系统设计的企业级版本发布与智能回滚自动化解决方案。平台围绕医院高值耗材管理的核心业务特点，构建了从发布申请到智能回滚的全流程自动化管控体系，涵盖**发布前置校验、多级审批流转、科室灰度发布与熔断机制、合规审计与复盘报表**四大核心维度，确保系统发布的安全性、可靠性和可追溯性。

### 核心设计理念

1. **安全第一**：四重质量门禁（UDI编码、库存、收费接口、扫码校验）确保发布前业务数据准确
2. **流程可控**：三级串行审批 + 紧急通道并行审批，兼顾效率与合规
3. **风险隔离**：按科室风险等级逐步灰度发布，最小化故障影响范围
4. **快速响应**：5分钟高频业务监控 + 三级熔断机制，异常自动回滚
5. **全程可溯**：所有操作留痕，合规自动审计，支持多维度复盘分析

---

## 核心业务逻辑脉络

### 1. 发布前置校验与多维质量门禁

#### 自动化准入检查

开发提交发布申请后，系统自动触发前置条件校验，包含四大核心维度：

| 校验维度 | 检查内容 | 阈值 | 权重 | 关键程度 |
|---------|---------|------|------|---------|
| **三码联动校验** | UDI编码、医保编码与院内收费编码的映射准确率 | 99.5% | 25% | 核心阻断项 |
| **库存准确率校验** | 中心库与科室二级库账物一致性 | 99.0% | 20% | 核心阻断项 |
| **收费对接状态校验** | HIS/EMR/医保结算接口连通性及"四价统一"校验 | 100% | 25% | 核心阻断项 |
| **UDI扫码校验** | 最小包装条码/RFID标签识别率与解析合规性 | 99.8% | 30% | 核心阻断项 |

#### 阻断与放行机制

- **自动阻断**：任一核心指标未达标，系统自动阻断发布流程，生成详细的修复建议报告
- **修复指引**：针对每项不通过指标，提供具体的修复建议和参考方案
- **重新校验**：问题修复后可重新触发前置校验，全部通过后方可进入审批环节

### 2. 分级审批流转与动态路由

#### 发布通道分类

系统根据发布类型自动识别发布通道：

| 通道类型 | 适用场景 | 审批模式 | 超时处理 |
|---------|---------|---------|---------|
| **常规迭代** | 常规功能迭代、性能优化 | 三级串行审批 | 72小时/48小时 |
| **紧急热修复** | 紧急Bug修复、安全漏洞修复、生产故障修复 | 并行审批/事后补签 | 2-4小时 |

#### 动态审批矩阵

**常规发布三级审批流程**：
1. **设备科审批**（耗材准入与临床使用评估）
   - 审批人：设备科主任、临床工程师
   - 最少审批人数：1人
   - 超时：72小时

2. **采购/财务审批**（集采政策、计费规则与资金结算评估）
   - 审批人：采购科主任、财务主管
   - 最少审批人数：1人
   - 超时：72小时

3. **信息科审批**（系统架构、数据安全与接口评估）
   - 审批人：信息科主任、安全 officer、架构师
   - 最少审批人数：2人
   - 超时：48小时

**紧急发布特殊规则**：
- 支持并行审批，缩短审批时长
- 支持事后补签，但需记录紧急原因及偏差报告
- 审批超时自动通过（需在24小时内完成补签）

### 3. 科室灰度发布、实时监控与自动熔断

#### 科室灰度策略

审批通过后，系统按预设的科室/病区风险等级逐步放量发布：

| 灰度阶段 | 科室类型 | 代表科室 | 流量比例 | 观察时长 |
|---------|---------|---------|---------|---------|
| **阶段1：低风险** | 普通病房、低值耗材科室 | 内科病房、外科病房、儿科、妇产科 | 10% | 1小时 |
| **阶段2：中风险** | 常规手术科室 | 普外科、骨科、泌尿外科、心胸外科 | 30% | 2小时 |
| **阶段3：高风险** | 核心手术室、高值耗材密集区 | 手术室、介入导管室、ICU、CCU、心内科导管室 | 100% | 4小时 |

#### 高频业务监控

灰度期间，系统每5分钟拉取核心业务指标：

| 监控指标 | 预警阈值 | 严重阈值 | 权重 |
|---------|---------|---------|------|
| UDI扫码失败率 | 1.0% | 3.0% | 30% |
| 智能柜/出库异常率 | 0.5% | 2.0% | 25% |
| 计费错误率（含超适应症/超价预警） | 0.3% | 1.0% | 30% |
| 系统响应时间（P95） | 2000ms | 5000ms | 15% |

#### 三级熔断机制

| 熔断级别 | 触发条件 | 执行动作 | 通知范围 |
|---------|---------|---------|---------|
| **预警（Warning）** | 任一指标达到预警阈值 | 暂停发布、发送告警 | 信息科、设备科 |
| **严重（Critical）** | 任一指标达到严重阈值 | 自动回滚当前阶段 | 所有干系人 |
| **灾难（Disaster）** | 多个指标同时达到严重阈值 | 全量回滚、紧急评审 | 所有干系人 + 院领导 |

### 4. 合规审计与复盘报表

#### 操作审计追踪

系统对所有关键操作进行全程审计追踪，包括：
- 发布申请创建与修改
- 前置校验执行与结果
- 审批流程与意见
- 灰度发布各阶段执行
- 监控告警与熔断触发
- 回滚操作与验证结果

#### 合规性自动检查

- **审批流程完整性**：检查审批流程是否完整执行，审批人数是否满足要求
- **灰度策略执行**：检查灰度发布是否按计划的科室、流量比例执行
- **回滚操作合规性**：检查回滚操作是否符合规范，验证是否完整
- **数据备份完整性**：检查发布前备份数据是否完整可用

#### 多维度报表

| 报表类型 | 内容 | 输出格式 |
|---------|------|---------|
| **发布总结报告** | 发布概览、前置校验结果、审批流程、灰度执行、监控指标、问题汇总 | Markdown、JSON、CSV |
| **合规审计报告** | 合规检查结果、问题清单、改进建议、审计日志 | Markdown、JSON、CSV |
| **故障复盘报告** | 问题描述、时间线、根因分析、影响范围、改进措施 | Markdown、JSON、CSV |
| **周度发布汇总** | 发布统计、成功率趋势、回滚统计、问题汇总 | Markdown、JSON、CSV |

---

## 系统架构

### 技术栈

- **开发语言**：Python 3.9+
- **数据持久化**：SQLite 3（支持迁移至MySQL/PostgreSQL）
- **配置管理**：YAML
- **通知渠道**：邮件、企业微信、短信
- **部署模式**：单机部署 / 容器化部署

### 模块架构

```
┌─────────────────────────────────────────────────────────┐
│                   主流程编排层 (main.py)                │
│  DeploymentOrchestrator - 统一调度所有模块               │
└─────────────┬───────────┬───────────┬───────────┬─────────┘
              │           │           │           │
┌─────────────▼─┐ ┌───────▼─────┐ ┌▼──────────┐ ┌▼──────────┐
│  前置校验模块 │ │  审批流转模块│ │ 灰度发布  │ │  监控熔断  │
│  pre_check.py│ │  approval.py│ │grayscale.py│ │monitoring.py│
└───────────────┘ └─────────────┘ └───────────┘ └─────┬─────┘
              │           │           │                 │
┌─────────────▼─┐ ┌───────▼─────┐ ┌▼──────────┐ ┌────▼─────┐
│  智能回滚模块 │ │  合规审计模块│ │  报表生成  │ │  数据层   │
│  rollback.py │ │   audit.py   │ │reporting.py│ │database.py│
└───────────────┘ └─────────────┘ └───────────┘ └─────┬─────┘
                                                        │
                                              ┌────────▼────────┐
                                              │  工具类模块      │
                                              │   utils.py       │
                                              └─────────────────┘
```

### 核心数据流

```
发布申请 → 前置校验 → 审批流转 → 灰度发布 → 实时监控 → 发布完成
                ↓          ↓          ↓          ↓
              阻断      拒绝/通过   熔断回滚   告警/回滚
                ↓          ↓          ↓          ↓
              修复     审批重提   回滚验证   复盘分析
                ↓          ↓          ↓          ↓
              重提     继续流程   恢复服务   流程优化
```

### 数据库设计

#### 核心数据表

| 表名 | 用途 |
|-----|------|
| `deployments` | 发布申请主表，记录所有发布请求 |
| `pre_check_results` | 前置校验结果明细表 |
| `approvals` | 审批流程记录表 |
| `grayscale_phases` | 灰度发布各阶段记录表 |
| `monitoring_metrics` | 监控指标时序数据表 |
| `circuit_breaker_events` | 熔断事件记录表 |
| `rollback_records` | 回滚操作记录表 |
| `audit_logs` | 操作审计日志表 |

---

## 目录结构

```
e:\work\d024\
├── config/
│   └── system_config.yaml      # 系统配置文件（所有业务规则、阈值、参数）
├── modules/
│   ├── __init__.py              # 模块导出
│   ├── utils.py                 # 工具类（配置、日志、通知、数据结构）
│   ├── database.py              # 数据库管理
│   ├── pre_check.py             # 前置校验引擎
│   ├── approval.py              # 审批流转引擎
│   ├── grayscale.py             # 灰度发布引擎
│   ├── monitoring.py            # 实时监控引擎
│   ├── rollback.py              # 智能回滚引擎
│   ├── audit.py                 # 合规审计模块
│   └── reporting.py             # 报表生成模块
├── data/
│   ├── deployment.db            # SQLite数据库
│   └── backup/                  # 发布前备份目录
├── logs/
│   └── deployment_YYYYMMDD.log  # 运行日志（按天滚动）
├── reports/                     # 报表输出目录
├── main.py                      # 主程序入口（CLI）
└── README.md                    # 本文档
```

---

## 快速开始

### 环境要求

- Python 3.9 或更高版本
- 依赖包：
  ```bash
  pip install pyyaml requests
  ```

### 安装与配置

1. **克隆或下载项目文件**到本地目录

2. **安装依赖**：
   ```bash
   pip install pyyaml requests
   ```

3. **配置系统参数**：
   编辑 `config/system_config.yaml`，根据实际情况修改：
   - 通知渠道配置（邮件、企业微信、短信）
   - 审批人员名单和联系方式
   - 各校验维度的阈值
   - 灰度发布科室列表
   - 监控指标阈值

4. **初始化系统**：
   首次运行会自动创建数据库、日志目录、备份目录和报表目录。

### 首次使用验证

```bash
# 查看帮助
python main.py --help

# 创建测试发布申请
python main.py create --version 1.0.0 --title "测试发布" --requester "测试" --requester-email "test@hospital.com"

# 查看发布列表
python main.py list

# 执行前置校验
python main.py precheck --deployment-id DEP-XXXXXXXXXXXX-XXXXXXXX

# 查看审计日志
python main.py audit --deployment-id DEP-XXXXXXXXXXXX-XXXXXXXX
```

---

## CLI 命令参考

### 1. 创建发布申请 (`create`)

```bash
python main.py create \
  --version 2.1.0 \
  --title "高值耗材UDI扫码功能优化" \
  --description "优化UDI扫码识别率，支持GS1-128和QR码" \
  --requester "开发组" \
  --requester-email "dev@hospital.com" \
  --channel normal \
  --risk-level medium \
  --affected-modules udi_scan inventory
```

**参数说明**：
- `--version`：版本号（必填）
- `--title`：发布标题
- `--description`：发布描述
- `--requester`：申请人
- `--requester-email`：申请人邮箱
- `--channel`：发布通道，`normal`（常规）或 `hotfix`（紧急）
- `--emergency-reason`：紧急原因（hotfix通道必填）
- `--risk-level`：风险等级，`low`/`medium`/`high`
- `--affected-modules`：受影响模块列表

### 2. 执行前置校验 (`precheck`)

```bash
python main.py precheck --deployment-id DEP-20260621073454-EEF3FB00
```

**参数说明**：
- `--deployment-id`：发布ID（必填）
- `--no-mock`：关闭模拟模式，连接真实系统进行校验

### 3. 处理审批 (`approve`)

```bash
# 批准
python main.py approve --deployment-id DEP-XXX --approver-id equipment_head --action approve --comment "同意发布"

# 拒绝
python main.py approve --deployment-id DEP-XXX --approver-id equipment_head --action reject --comment "存在UDI映射问题"

# 转交
python main.py approve --deployment-id DEP-XXX --approver-id equipment_head --action delegate --comment "请李工审核"

# 事后补签（仅hotfix通道）
python main.py approve --deployment-id DEP-XXX --approver-id equipment_head --action approve --post-signed
```

**参数说明**：
- `--deployment-id`：发布ID（必填）
- `--approver-id`：审批人ID（必填）
- `--action`：审批动作，`approve`/`reject`/`delegate`（必填）
- `--comment`：审批意见
- `--post-signed`：事后补签标记

### 4. 执行完整发布流程 (`deploy`)

```bash
python main.py deploy \
  --version 2.1.0 \
  --title "高值耗材管理系统热修复" \
  --channel normal \
  --requester "开发组" \
  --requester-email "dev@hospital.com" \
  --auto-approve
```

**参数说明**：
- `--version`：版本号（必填）
- `--title`：发布标题
- `--channel`：发布通道
- `--requester`：申请人
- `--requester-email`：申请人邮箱
- `--auto-approve`：自动审批所有步骤（仅用于测试）
- `--no-mock`：关闭模拟模式

**注意**：此命令会自动执行完整的发布流程：创建申请 → 前置校验 → 审批流转 → 灰度发布 → 实时监控 → 发布完成。

### 5. 灰度发布管理 (`grayscale`)

```bash
# 初始化灰度发布
python main.py grayscale --deployment-id DEP-XXX --action start

# 执行指定灰度阶段
python main.py grayscale --deployment-id DEP-XXX --action phase --phase 1

# 完成指定灰度阶段
python main.py grayscale --deployment-id DEP-XXX --action complete --phase 1
```

**参数说明**：
- `--deployment-id`：发布ID（必填）
- `--action`：操作类型，`start`/`phase`/`complete`（必填）
- `--phase`：阶段编号（phase和complete操作必填）
- `--no-mock`：关闭模拟模式

### 6. 执行回滚 (`rollback`)

```bash
# 回滚当前阶段
python main.py rollback --deployment-id DEP-XXX --phase 2 --reason "UDI扫码失败率过高" --scope current_phase

# 全量回滚
python main.py rollback --deployment-id DEP-XXX --phase 2 --reason "计费系统异常" --scope full
```

**参数说明**：
- `--deployment-id`：发布ID（必填）
- `--phase`：当前阶段（必填）
- `--reason`：回滚原因（必填）
- `--scope`：回滚范围，`current_phase`/`full`/`specific_depts`

### 7. 生成报表 (`report`)

```bash
# 发布总结报告
python main.py report --type deployment_summary --deployment-id DEP-XXX

# 合规审计报告
python main.py report --type compliance_audit --deployment-id DEP-XXX

# 故障复盘报告
python main.py report --type post_mortem --deployment-id DEP-XXX

# 周度汇总报告
python main.py report --type weekly_summary --start-date 2026-06-14 --end-date 2026-06-21
```

**参数说明**：
- `--type`：报表类型（必填）
  - `deployment_summary`：发布总结
  - `compliance_audit`：合规审计
  - `post_mortem`：故障复盘
  - `weekly_summary`：周度汇总
- `--deployment-id`：发布ID（部分报表类型需要）
- `--start-date`：开始日期（YYYY-MM-DD）
- `--end-date`：结束日期（YYYY-MM-DD）

### 8. 列出发布 (`list`)

```bash
# 列出所有发布
python main.py list

# 按状态过滤
python main.py list --status pre_check_failed

# 限制返回数量
python main.py list --limit 10
```

### 9. 审计日志 (`audit`)

```bash
# 查看指定发布的审计日志
python main.py audit --deployment-id DEP-XXX

# 查看所有审计日志（最近500条）
python main.py audit --limit 500

# 导出审计日志
python main.py audit --export ./reports/audit_log.json
```

### 10. 合规检查 (`compliance`)

```bash
python main.py compliance --deployment-id DEP-XXX
```

---

## API 接口说明

### DeploymentOrchestrator 类

主流程编排器，提供统一的发布管理接口。

```python
from main import DeploymentOrchestrator

orchestrator = DeploymentOrchestrator()
```

#### 核心方法

| 方法 | 说明 |
|-----|------|
| `create_deployment_request(**kwargs)` | 创建发布申请 |
| `run_pre_check(deployment_id, mock_mode=True)` | 执行前置校验 |
| `start_approval_flow(deployment_id)` | 启动审批流程 |
| `process_approval(deployment_id, approver_id, action, ...)` | 处理审批 |
| `start_grayscale_release(deployment_id, mock_mode=True)` | 启动灰度发布 |
| `execute_grayscale_phase(deployment_id, phase_num, ...)` | 执行灰度阶段 |
| `start_monitoring(deployment_id, phase, interval=None)` | 启动监控 |
| `stop_monitoring(deployment_id)` | 停止监控 |
| `complete_grayscale_phase(deployment_id, phase, ...)` | 完成灰度阶段 |
| `initiate_rollback(deployment_id, phase, reason, ...)` | 启动回滚 |
| `run_full_deployment(deployment, ...)` | 执行完整发布流程 |
| `run_compliance_check(deployment_id)` | 执行合规检查 |
| `generate_report(report_type, ...)` | 生成报表 |
| `list_deployments(status=None, limit=100)` | 列出发布 |
| `get_deployment(deployment_id)` | 获取发布详情 |
| `get_audit_trail(deployment_id=None, limit=500)` | 获取审计追踪 |

### 数据结构

#### DeploymentRequest

发布请求数据结构：

```python
@dataclass
class DeploymentRequest:
    deployment_id: str           # 发布ID
    version: str                 # 版本号
    title: str                   # 标题
    description: str             # 描述
    requester: str               # 申请人
    requester_email: str         # 申请人邮箱
    channel: str = "normal"      # 发布通道
    emergency_reason: str = None # 紧急原因
    change_type: str = "iteration" # 变更类型
    affected_modules: List[str]  # 受影响模块
    risk_level: str = "medium"   # 风险等级
    status: DeploymentStatus     # 状态
    current_phase: int = 0       # 当前灰度阶段
```

#### DeploymentStatus 枚举

发布状态枚举：

```python
class DeploymentStatus(Enum):
    PENDING = "pending"                    # 待处理
    PRE_CHECK_IN_PROGRESS = "pre_check_in_progress"  # 前置校验中
    PRE_CHECK_PASSED = "pre_check_passed"            # 前置校验通过
    PRE_CHECK_FAILED = "pre_check_failed"            # 前置校验失败
    APPROVAL_PENDING = "approval_pending"            # 待审批
    APPROVAL_IN_PROGRESS = "approval_in_progress"    # 审批中
    APPROVED = "approved"                            # 已批准
    REJECTED = "rejected"                            # 已拒绝
    GRAYSCALE_IN_PROGRESS = "grayscale_in_progress"  # 灰度中
    GRAYSCALE_PAUSED = "grayscale_paused"            # 灰度暂停
    ROLLBACK_IN_PROGRESS = "rollback_in_progress"    # 回滚中
    ROLLBACK_COMPLETED = "rollback_completed"        # 回滚完成
    DEPLOYMENT_COMPLETED = "deployment_completed"    # 发布完成
    CANCELLED = "cancelled"                          # 已取消
```

---

## 配置说明

所有业务规则、阈值和参数都在 `config/system_config.yaml` 中配置。以下是核心配置项说明：

### 前置校验配置 (`pre_check`)

```yaml
pre_check:
  udi_mapping:
    threshold: 99.5      # UDI映射准确率阈值
    weight: 25           # 权重
    critical: true       # 是否核心阻断项
    sample_size: 1000    # 采样数量
  inventory_accuracy:
    threshold: 99.0      # 库存准确率阈值
    weight: 20
    critical: true
    tolerance: 0.01      # 容差
  charging_interface:
    threshold: 100       # 接口连通性阈值（必须100%）
    weight: 25
    critical: true
  udi_scan:
    threshold: 99.8      # UDI扫码识别率阈值
    weight: 30
    critical: true
    sample_size: 500
```

### 审批流程配置 (`approval`)

```yaml
approval:
  channels:
    normal:
      flow:
        - step: 1
          role: "equipment_department"
          timeout: 72          # 超时时间（小时）
          min_approve: 1      # 最少审批人数
        - step: 2
          role: "procurement_finance"
          timeout: 72
          min_approve: 1
        - step: 3
          role: "it_department"
          timeout: 48
          min_approve: 2
    hotfix:
      allow_parallel: true    # 允许并行审批
      allow_post_sign: true   # 允许事后补签
      post_sign_timeout: 24   # 补签超时
```

### 灰度策略配置 (`grayscale`)

```yaml
grayscale:
  strategies:
    department_level:
      phases:
        - phase: 1
          name: "低风险科室灰度"
          departments: ["内科病房", "外科病房", ...]
          traffic_percentage: 10
          duration: 3600       # 观察时长（秒）
        - phase: 2
          name: "中风险科室灰度"
          departments: ["普外科", "骨科", ...]
          traffic_percentage: 30
          duration: 7200
        - phase: 3
          name: "高风险科室灰度"
          departments: ["手术室", "介入导管室", ...]
          traffic_percentage: 100
          duration: 14400
```

### 监控与熔断配置 (`monitoring`, `circuit_breaker`)

```yaml
monitoring:
  interval: 300               # 监控间隔（秒）
  metrics:
    udi_scan_failure_rate:
      warning_threshold: 1.0   # 预警阈值
      critical_threshold: 3.0  # 严重阈值
      weight: 30

circuit_breaker:
  auto_rollback: true          # 自动回滚
  consecutive_failures: 3      # 连续失败次数
  levels:
    warning:
      action: "notify"         # 仅通知
      pause_rollout: true      # 暂停发布
    critical:
      action: "rollback_current" # 回滚当前阶段
      auto_rollback: true
    disaster:
      action: "full_rollback"  # 全量回滚
      auto_rollback: true
```

---

## 部署指南

### 单机部署

1. **准备环境**：
   - 安装 Python 3.9+
   - 安装依赖：`pip install pyyaml requests`

2. **部署文件**：
   - 将项目文件复制到目标服务器目录（如 `/opt/deployment-system/`）

3. **配置系统**：
   - 修改 `config/system_config.yaml`
   - 配置通知渠道（邮件、企业微信、短信）
   - 配置审批人员名单

4. **设置定时任务**（可选）：
   ```bash
   # 每周一凌晨生成上周发布汇总
   0 0 * * 1 cd /opt/deployment-system && python main.py report --type weekly_summary
   ```

5. **设置日志轮转**：
   系统已内置按天日志轮转，保留30天日志。

### 容器化部署

```dockerfile
FROM python:3.9-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

VOLUME ["/app/data", "/app/logs", "/app/reports"]

CMD ["python", "main.py", "--help"]
```

---

## 最佳实践

### 发布前准备

1. **完善测试报告**：在发布申请中附上测试报告链接
2. **准备回滚方案**：提前制定详细的回滚计划
3. **通知干系人**：提前告知相关科室发布时间和可能的影响

### 发布过程中

1. **密切关注监控**：灰度期间安排专人值守，关注监控指标
2. **及时响应告警**：收到告警后及时评估，必要时手动回滚
3. **保持沟通畅通**：与临床科室保持沟通，及时收集反馈

### 发布后

1. **执行合规检查**：发布完成后自动执行合规审计
2. **生成发布总结**：生成详细的发布总结报告
3. **组织复盘会议**：如遇问题，及时组织复盘，制定改进措施
4. **持续优化流程**：根据复盘结果持续优化发布流程和阈值配置

---

## 常见问题

### Q1: 如何接入真实的业务系统进行校验？

A: 将 `pre_check.py` 中各校验方法的 `mock_mode` 设置为 `False`，并实现对应的真实接口调用逻辑。系统已预留了接口位置，只需替换模拟数据生成逻辑即可。

### Q2: 如何配置企业微信通知？

A: 在 `config/system_config.yaml` 中修改 `notification.wechat.webhook_url` 为实际的企业微信机器人Webhook地址。

### Q3: 如何修改审批人员配置？

A: 在 `config/system_config.yaml` 的 `approval.approvers` 部分修改或添加审批人员信息。

### Q4: 如何调整监控阈值？

A: 在 `config/system_config.yaml` 的 `monitoring.metrics` 部分调整各指标的 `warning_threshold` 和 `critical_threshold`。

### Q5: 数据会保存多长时间？

A: 审计日志默认保留365天，监控指标默认保留90天。可在配置文件中修改 `audit.log_retention` 和 `monitoring.data_retention`。

### Q6: 如何导出数据进行离线分析？

A: 使用 `audit --export` 命令导出审计日志，或直接复制 `data/deployment.db` 数据库文件进行离线分析。

---

## 版本历史

| 版本 | 日期 | 说明 |
|-----|------|------|
| 2.0.0 | 2026-06-21 | 完整实现四大核心模块 |
| 1.0.0 | - | 初始版本 |

---

## 技术支持

如遇问题，请检查：
1. 运行日志：`logs/deployment_YYYYMMDD.log`
2. 数据库：`data/deployment.db`
3. 配置文件：`config/system_config.yaml`

---

## 附录：业务场景示例

### 场景1：常规功能迭代发布

**流程**：
1. 开发提交发布申请（v2.1.0，UDI扫码优化）
2. 系统自动执行前置校验（全部通过，得分99.6）
3. 设备科审批通过（张主任）
4. 采购/财务审批通过（王主任）
5. 信息科审批通过（陈主任 + 周架构师）
6. 灰度阶段1（普通病房，10%流量，观察1小时）
7. 监控指标正常，进入阶段2（手术科室，30%流量，观察2小时）
8. 监控指标正常，进入阶段3（手术室，100%流量，观察4小时）
9. 全部指标正常，发布成功
10. 自动生成发布总结报告和合规审计报告

### 场景2：紧急热修复发布

**流程**：
1. 发现生产环境计费异常，创建紧急发布申请（hotfix通道）
2. 前置校验快速通过
3. 并行启动三级审批（2小时超时自动通过）
4. 跳过灰度阶段1，直接进入阶段2（同时通知所有科室）
5. 监控发现计费错误率达到1.2%（超过严重阈值1.0%）
6. 自动触发严重熔断，回滚当前阶段
7. 回滚验证通过，服务恢复
8. 生成故障复盘报告，组织复盘会议
9. 问题修复后重新走发布流程

### 场景3：熔断触发自动回滚

**流程**：
1. 灰度发布阶段3（手术室，100%流量）
2. 监控发现UDI扫码失败率达到3.5%（超过严重阈值3.0%）
3. 系统记录监控告警，触发严重熔断
4. 自动暂停发布，发送多渠道告警
5. 自动执行当前阶段回滚
6. 回滚执行完成，自动执行三步验证：
   - 健康检查：通过
   - 冒烟测试：通过
   - 指标检查：通过
7. 回滚成功，更新发布状态为已回滚
8. 通知所有干系人回滚完成
9. 生成故障复盘报告

---

*本文档最后更新：2026-06-21*
