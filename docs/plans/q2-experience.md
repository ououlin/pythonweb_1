# Q2 实施 Plan：体验与智能化

> 来源：[`docs/ROADMAP.md`](../ROADMAP.md) Q2 milestone 拆解。
>
> 目的：从"能用"到"好用"，提升用户体验和产品智能化水平。Q2 聚焦性能优化、实时互动、AI 能力和移动端体验。

---

## 目标与验收

**目标**：4-6 周内交付"体验与智能化"升级，实现 MAU 1 万 / DAU 2 千的里程碑。

**验收标准**

1. 后端 API 化完成，前端可独立部署
2. 异步任务处理（徽章/推送/排行榜）响应时间 < 1s
3. 实时对战功能可用，WebSocket 连接稳定
4. 埋点数据完整，基础看板可查看核心指标
5. AI 助教能自动讲解错题
6. PWA 可用，移动端体验流畅

---

## 核心技术升级

### 1. DRF API 化

将现有 Django 视图层重构为 RESTful API，为 Next.js 前端提供数据接口。

**API 设计原则**

| 原则 | 说明 |
|---|---|
| RESTful | 资源导向，使用正确的 HTTP 方法 |
| 版本控制 | `/api/v1/` 前缀，支持平滑升级 |
| 认证 | JWT + Session 双认证，OAuth2 预留 |
| 分页 | 列表接口统一分页，默认 20 条/页 |
| 错误处理 | 统一错误响应格式，包含错误码和提示 |

**API 模块划分**

| 模块 | 端点 | 说明 |
|---|---|---|
| **认证** | `/api/v1/auth/` | 登录、注册、刷新 token |
| **用户** | `/api/v1/users/` | 用户信息、profile、头像 |
| **学习路径** | `/api/v1/paths/` | 路径、模块、关卡列表 |
| **学习进度** | `/api/v1/progress/` | 关卡完成、XP、等级 |
| **副本** | `/api/v1/dungeons/` | 副本列表、关卡详情、游戏结果 |
| **战斗** | `/api/v1/battle/` | 技能使用、战斗日志 |
| **班级** | `/api/v1/classrooms/` | 班级、成员、邀请码 |
| **作业** | `/api/v1/assignments/` | 作业列表、提交、评分 |
| **排行榜** | `/api/v1/leaderboard/` | 全站排行、班级排行 |
| **AI 助教** | `/api/v1/ai/` | 错题讲解、学习建议 |

**序列化器设计**

```python
# 示例：学习进度序列化器
class LessonProgressSerializer(serializers.ModelSerializer):
    lesson_title = serializers.CharField(source='lesson.title', read_only=True)
    lesson_icon = serializers.CharField(source='lesson.icon', read_only=True)
    
    class Meta:
        model = LessonProgress
        fields = ['id', 'lesson', 'lesson_title', 'lesson_icon', 
                  'is_completed', 'completed_at', 'score', 'attempt_count']
```

### 2. Celery + Redis 异步任务

将耗时操作异步化，提升响应速度。

**任务队列设计**

| 任务 | 队列 | 说明 |
|---|---|---|
| **徽章发放** | `badge` | 用户达成条件后异步发放徽章 |
| **排行榜更新** | `leaderboard` | 定时重算排行榜（每 5 分钟） |
| **学习推送** | `notify` | 基于遗忘曲线的复习提醒 |
| **邮件发送** | `mail` | 验证邮件、通知邮件 |
| **数据统计** | `analytics` | 学习行为统计聚合 |

**任务优先级**

| 优先级 | 队列 | 说明 |
|---|---|---|
| 高 | `badge` | 徽章即时性要求高 |
| 中 | `notify`, `mail` | 推送和邮件 |
| 低 | `leaderboard`, `analytics` | 定时任务 |

### 3. WebSocket 实时对战

实现实时 PvP 和组队副本功能。

**架构设计**

```
客户端 ↔ WebSocket 网关 ↔ 房间管理器 ↔ 战斗引擎
```

**消息协议**

| 消息类型 | 方向 | 说明 |
|---|---|---|
| `join_room` | 客户端 → 服务端 | 请求加入房间 |
| `room_info` | 服务端 → 客户端 | 房间信息（玩家列表、状态） |
| `player_ready` | 客户端 → 服务端 | 玩家准备就绪 |
| `battle_start` | 服务端 → 客户端 | 战斗开始 |
| `player_action` | 客户端 → 服务端 | 玩家操作（使用技能等） |
| `battle_update` | 服务端 → 客户端 | 战斗状态更新 |
| `battle_end` | 服务端 → 客户端 | 战斗结束 |

**房间状态**

```python
class RoomState(Enum):
    WAITING = 'waiting'      # 等待玩家加入
    READYING = 'readying'    # 玩家准备中
    BATTLE = 'battle'        # 战斗进行中
    ENDED = 'ended'          # 战斗结束
```

### 4. 埋点 SDK + ClickHouse

建立完整的数据采集和分析体系。

**埋点事件定义**

| 事件名 | 触发时机 | 关键属性 |
|---|---|---|
| `user.register` | 用户注册 | `user_id`, `channel`, `device` |
| `user.login` | 用户登录 | `user_id`, `login_method`, `device` |
| `lesson.start` | 开始学习关卡 | `user_id`, `lesson_id`, `from` |
| `lesson.completed` | 完成关卡 | `user_id`, `lesson_id`, `score`, `time_spent` |
| `dungeon.enter` | 进入副本 | `user_id`, `dungeon_id` |
| `dungeon.completed` | 通关副本 | `user_id`, `dungeon_id`, `score`, `time_spent` |
| `skill.use` | 使用技能 | `user_id`, `skill_id`, `battle_id` |
| `assignment.submit` | 提交作业 | `user_id`, `assignment_id`, `lesson_id` |
| `classroom.join` | 加入班级 | `user_id`, `classroom_id`, `invite_code` |

**看板指标**

| 指标 | 计算方式 | 展示 |
|---|---|---|
| DAU | 每日活跃用户数 | 折线图 |
| WAU | 每周活跃用户数 | 折线图 |
| MAU | 每月活跃用户数 | 折线图 |
| 学习时长 | 平均每次学习时长 | 柱状图 |
| 完成率 | 关卡完成数 / 尝试数 | 百分比 |
| 副本通关率 | 副本通关数 / 进入数 | 百分比 |

### 5. AI 助教 v1

接入 AI 模型，实现错题自动讲解功能。

**功能设计**

| 功能 | 说明 |
|---|---|
| **错题讲解** | 分析错题，生成详细讲解 |
| **学习建议** | 根据学习历史推荐下一个关卡 |
| **代码解释** | 解释代码片段含义 |
| **题目生成** | 生成类似的练习题 |

**API 设计**

```python
class AIExplainRequest(serializers.Serializer):
    question_id = serializers.IntegerField()
    user_answer = serializers.CharField()
    correct_answer = serializers.CharField()
    context = serializers.JSONField(required=False)

class AIExplainResponse(serializers.Serializer):
    explanation = serializers.CharField()
    related_topics = serializers.ListField(child=serializers.CharField())
    recommended_lessons = serializers.ListField(child=serializers.IntegerField())
```

**模型选择策略**

| 场景 | 模型 | 原因 |
|---|---|---|
| 错题讲解 | Claude 3.5 Sonnet | 长上下文，解释能力强 |
| 代码解释 | DeepSeek-Coder | 代码理解能力强 |
| 题目生成 | GPT-4o | 生成质量高 |

### 6. PWA 移动端适配

实现渐进式 Web 应用，提升移动端体验。

**PWA 特性**

| 特性 | 说明 |
|---|---|
| **离线访问** | Service Worker 缓存静态资源 |
| **添加到主屏幕** | manifest.json 配置 |
| **推送通知** | Web Push API |
| **响应式设计** | 适配不同屏幕尺寸 |

**移动端优化**

| 优化项 | 说明 |
|---|---|
| 触屏友好 | 按钮尺寸 ≥ 48px，间距 ≥ 8px |
| 虚拟键盘适配 | 输入框自动滚动到可见区域 |
| 手势支持 | 滑动导航、下拉刷新 |
| 性能优化 | 图片懒加载、代码分割 |

---

## 6 个 Sprint（每个约 3 工作日）

### Sprint 1 · DRF API 化（基础）

- [ ] 安装 DRF + djangorestframework-simplejwt
- [ ] 配置 API 路由 `/api/v1/`
- [ ] 实现认证模块 API（登录/注册/刷新）
- [ ] 实现用户模块 API（profile/头像）
- [ ] 实现学习路径模块 API（路径/模块/关卡）
- [ ] 单元测试：API 响应格式、认证、权限

✅ **Deliverable**：基础 API 可用，前端可调用

### Sprint 2 · 进度与副本 API

- [ ] 实现学习进度 API（关卡完成/XP/等级）
- [ ] 实现副本 API（列表/详情/游戏结果提交）
- [ ] 实现战斗 API（技能使用/战斗日志）
- [ ] 实现排行榜 API（全站/班级）
- [ ] API 文档（drf-spectacular）
- [ ] 集成测试：API 全链路

✅ **Deliverable**：学习主循环 API 完整

### Sprint 3 · Celery + Redis 异步任务

- [ ] 安装 Celery + Redis
- [ ] 配置任务队列（badge/leaderboard/notify/mail/analytics）
- [ ] 实现徽章发放任务
- [ ] 实现排行榜定时更新任务
- [ ] 实现学习推送任务
- [ ] 单元测试：任务执行、重试、失败处理

✅ **Deliverable**：异步任务可用，响应时间 < 1s

### Sprint 4 · WebSocket 实时对战

- [ ] 安装 django-channels
- [ ] 配置 WebSocket 路由
- [ ] 实现房间管理器（创建/加入/离开）
- [ ] 实现实时对战逻辑（回合制）
- [ ] 前端 WebSocket 客户端
- [ ] 集成测试：实时对战全流程

✅ **Deliverable**：双人实时对战可用

### Sprint 5 · 埋点 + AI 助教

- [ ] 安装 ClickHouse（本地 Docker）
- [ ] 实现埋点 SDK（前端事件采集）
- [ ] 实现埋点接收 API
- [ ] 实现基础看板（DAU/WAU/MAU/学习时长）
- [ ] 接入 AI 模型（Claude/DeepSeek）
- [ ] 实现错题讲解 API
- [ ] 测试：埋点数据完整性、AI 响应质量

✅ **Deliverable**：埋点完整，AI 助教可用

### Sprint 6 · PWA + 收尾

- [ ] 配置 PWA（manifest.json / Service Worker）
- [ ] 移动端响应式优化（触屏/键盘/手势）
- [ ] 性能优化（懒加载/代码分割）
- [ ] Web Push 推送通知
- [ ] 更新 ROADMAP、CHANGELOG、README
- [ ] 部署验证（Docker + docker-compose）

✅ **Deliverable**：PWA 可用，Q2 全部功能闭环

---

## 技术架构变更

### 前后端分离架构

```
┌─────────────────────────────────────────────────────┐
│                    Next.js 前端                      │
│  (页面渲染 / 交互逻辑 / 状态管理 / 游戏引擎)           │
└─────────────────────────────┬───────────────────────┘
                              │ HTTP / WebSocket
┌─────────────────────────────▼───────────────────────┐
│                    Django 后端                       │
│  ┌─────────────┬─────────────┬───────────────────┐  │
│  │   DRF API   │ WebSocket   │   Admin 后台      │  │
│  └──────┬──────┴──────┬──────┴─────────┬─────────┘  │
│         │             │                 │            │
│  ┌──────▼──────┐ ┌────▼──────┐ ┌───────▼───────┐   │
│  │  Services   │ │ Celery    │ │  Management   │   │
│  │  (业务逻辑) │ │ (异步任务)│ │   (命令)      │   │
│  └──────┬──────┘ └────┬──────┘ └───────┬───────┘   │
│         │             │                 │            │
└─────────┼─────────────┼────────────────┼────────────┘
          │             │                │
┌─────────▼─────────────▼────────────────▼────────────┐
│              PostgreSQL + Redis + ClickHouse        │
└─────────────────────────────────────────────────────┘
```

### 关键依赖版本

| 依赖 | 版本 | 说明 |
|---|---|---|
| django-rest-framework | ^3.15 | REST API 框架 |
| djangorestframework-simplejwt | ^5.3 | JWT 认证 |
| drf-spectacular | ^0.27 | API 文档 |
| celery | ^5.3 | 异步任务 |
| redis | ^5.0 | 缓存/消息队列 |
| django-channels | ^4.0 | WebSocket |
| channels-redis | ^4.1 | WebSocket 通道层 |
| clickhouse-driver | ^0.2.6 | ClickHouse 客户端 |

---

## 测试计划

| 层级 | 文件 | 关键 case |
|---|---|---|
| **单元** | `test_api_auth.py` | 登录/注册/刷新 token，权限验证 |
| **单元** | `test_api_progress.py` | 进度创建/更新/查询，XP 计算 |
| **单元** | `test_celery_tasks.py` | 徽章发放、排行榜更新、任务重试 |
| **集成** | `test_websocket_battle.py` | 房间创建、加入、对战全流程 |
| **集成** | `test_ai_assistant.py` | 错题讲解、学习建议、代码解释 |
| **E2E** | `test_pwa.py` | 离线访问、添加主屏幕、推送通知 |

测试覆盖率 target：API 层 > 80%，异步任务 > 90%。

---

## 风险与对冲

| 风险 | 等级 | 对冲 |
|---|---|---|
| **WebSocket 并发连接** | 高 | 使用 Redis 作为通道层，水平扩展 |
| **AI 调用成本** | 中 | 缓存常见问题的答案，设置调用限额 |
| **PWA 兼容性** | 中 | 优先支持 Chrome/Edge，Safari 降级处理 |
| **ClickHouse 运维** | 中 | 本地用 Docker，生产用托管服务 |
| **API 向后兼容** | 中 | 版本控制，废弃端点给出迁移指引 |
| **实时对战同步问题** | 高 | 服务端权威状态，客户端乐观更新 |

---

## Q2 范围外（明确不做）

避免边界蔓延，下列 Q3 才做：

- ❌ React Native 移动端 App
- ❌ 多租户架构（学校隔离）
- ❌ 订阅计费系统
- ❌ 内容市场
- ❌ LTI 1.3 接入
- ❌ 个性化推荐引擎

---

## 与现有代码的接触面

| 文件 | 改动 |
|---|---|
| `ai_path_system/settings/` | + API 配置、Celery 配置、Channels 配置 |
| `ai_path_system/urls.py` | + `/api/v1/` 路由入口 |
| `learning/api/` | 新增（~500 行，serializers + viewsets） |
| `learning/consumers.py` | 新增（WebSocket 消费者） |
| `learning/tasks.py` | 新增（Celery 任务定义） |
| `learning/services/ai.py` | 新增（AI 助教服务） |
| `static/learning/js/analytics.js` | 新增（埋点 SDK） |
| `tests/test_api_*.py` | 新增（API 测试） |

总改动约 2000-3000 行新增 / 500 行修改。

---

## 执行追踪

每完成一个 sprint，把对应 checkbox 勾掉，并在下方写一行 retro：

### Sprint Retro
- Sprint 1 retro: _待开始_
- Sprint 2 retro: _待开始_
- Sprint 3 retro: _待开始_
- Sprint 4 retro: _待开始_
- Sprint 5 retro: _待开始_
- Sprint 6 retro: _待开始_

完成全部 6 个 sprint 后，把这份文档移到 `docs/plans/done/q2-experience.md`，并在 `docs/ROADMAP.md` 勾掉 Q2 对应项 + 在 `docs/CHANGELOG.md` 写一段总结。
