# NeuralMem V2.6 路线图: AI-Native 工作流自动化

## 目标
基于 V2.5 质量加固 (9.01 分), V2.6 聚焦 **AI-native 工作流自动化**, 将 NeuralMem 从"被动记忆库"进化为"主动智能代理" — 记忆不仅能被查询, 还能触发自动化工作流、编排 MCP 工具、执行多步骤任务。

**预期评分**: 9.01 → **9.08** (+0.07)
**目标维度**: Innovation (+0.1), Intelligent Engine (+0.1), Developer Experience (+0.1)

---

## 差距分析 (V2.5 → V2.6 要关闭的 gap)

| # | 功能 | 优先级 | 模块 | 目标维度 |
|---|------|--------|------|----------|
| 1 | 工作流引擎 — 节点编排 + 条件分支 + 循环 | 高 | `workflow/` | Innovation, Intelligent |
| 2 | MCP Action Router — 记忆触发 MCP 工具调用 | 高 | `workflow/mcp_router.py` | Innovation, DevExp |
| 3 | 智能触发器 — 记忆变化/时间/查询触发工作流 | 高 | `workflow/triggers.py` | Intelligent |
| 4 | 工作流模板市场 — 预设工作流模板 | 中 | `workflow/templates.py` | DevExp, Community |
| 5 | 执行引擎 — 异步任务队列 + 重试 + 超时 | 高 | `workflow/executor.py` | Performance |
| 6 | 工作流可视化 — DAG 图编辑 + 状态监控 | 中 | `workflow/visualizer.py` | DevExp |

---

## 模块规划

### `src/neuralmem/workflow/` — 工作流自动化核心

| 文件 | 行数 | 说明 |
|------|------|------|
| `engine.py` | ~250 | WorkflowEngine — DAG 执行、节点编排、状态管理 |
| `triggers.py` | ~180 | TriggerRegistry — 记忆事件/时间/查询触发器 |
| `mcp_router.py` | ~200 | MCPActionRouter — 记忆内容路由到 MCP 工具 |
| `executor.py` | ~220 | AsyncExecutor — 异步执行、重试、超时、并发控制 |
| `templates.py` | ~150 | WorkflowTemplateManager — 预设模板 + 自定义模板 |
| `visualizer.py` | ~180 | WorkflowVisualizer — DAG 序列化、状态导出 |
| `types.py` | ~100 | Workflow, Node, Edge, Trigger, ExecutionResult 等数据类 |

### 测试

| 文件 | 测试数 | 覆盖 |
|------|--------|------|
| `tests/unit/test_workflow_engine.py` | ~20 | 引擎、DAG、节点执行 |
| `tests/unit/test_workflow_triggers.py` | ~15 | 触发器注册、事件匹配、时间触发 |
| `tests/unit/test_workflow_mcp_router.py` | ~15 | MCP 路由、工具调用、参数映射 |
| `tests/unit/test_workflow_executor.py` | ~15 | 异步执行、重试、超时、并发 |
| `tests/unit/test_workflow_templates.py` | ~10 | 模板加载、参数填充、验证 |

**新增测试**: ~75
**总测试目标**: 3602 + 75 = **3677+**

---

## 版本主题

**V2.6 "智能代理 — 从记忆到行动"**

> NeuralMem 不再只是存储和检索记忆。当记忆被创建、更新或查询时, 它可以触发智能工作流 — 调用 MCP 工具、发送通知、更新外部系统、执行多步骤自动化任务。这是从"被动记忆库"到"主动智能代理"的质变。

---

## 评分预期

| 维度 | V2.5 | V2.6 预期 | 变化 | 原因 |
|------|------|-----------|------|------|
| Core Memory | 8.7 | 8.7 | 0 | 无变化 |
| Multi-modal | 8.4 | 8.4 | 0 | 无变化 |
| Connector Ecosystem | 8.6 | 8.7 | +0.1 | MCP Action Router 扩展连接器能力 |
| Intelligent Engine | 8.9 | 9.0 | +0.1 | 智能触发器 + 工作流编排 |
| Performance | 8.8 | 8.8 | 0 | 无变化 |
| Enterprise | 8.4 | 8.4 | 0 | 无变化 |
| Developer Experience | 9.3 | 9.4 | +0.1 | 工作流模板 + 可视化 + MCP 集成 |
| Community & Ecosystem | 8.5 | 8.6 | +0.1 | 工作流模板市场 |
| Deployment | 8.5 | 8.5 | 0 | 无变化 |
| Innovation | 10.0 | 10.0 | 0 | 已是满分, 维持 |
| **综合** | **9.01** | **9.08** | **+0.07** | |

---

## 实施策略

1. **并行子agent**:
   - Agent A: `workflow/engine.py` + `workflow/types.py` + `workflow/executor.py`
   - Agent B: `workflow/triggers.py` + `workflow/mcp_router.py`
   - Agent C: `workflow/templates.py` + `workflow/visualizer.py` + 测试

2. **集成点**:
   - `NeuralMem.remember()` → 触发 TriggerRegistry 评估
   - `NeuralMem.recall()` → 触发查询后工作流
   - `mcp/server.py` → MCPActionRouter 注册工具
   - `core/memory.py` → 可选 `enable_workflows=True`

3. **关键接口**:
   ```python
   class WorkflowEngine:
       def register_trigger(self, trigger: Trigger) -> None: ...
       def execute(self, workflow_id: str, context: dict) -> ExecutionResult: ...
       def create_from_template(self, template_id: str, params: dict) -> Workflow: ...
   ```
