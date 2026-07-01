# Liou — 从 Demo 到企业级的演进规划

> 本文档是产品 / 技术 / 商业三轴长期路线图。基线版本：当前已完成"AI 学习路径 + 副本闯关"主循环、现代化前端、战斗引擎重构。
>
> 维护方式：路线图按季度滚动更新；架构决策另写 `docs/adr/` 单篇。

---

## 0. 当前盘点

**已有资产**
- Django 5 单体、SQLite/MySQL、模板渲染
- 完整的"路径 / 模块 / 关卡 / 经验 / 徽章 / 排行榜"循环
- 副本战斗引擎（`learning/battle.py`），7 种小游戏
- 现代化前端（无 emoji 装饰、卡片微动效、对峙 HUD）

**短板**
- 仅有"学生"单一角色；教师 / 班级 / 学校 / 作业等 B 端能力为零
- 单 monolith、无缓存、无队列、无监控、无 CI
- 内容靠 `seed_demo` 灌库，没有真正的内容生产 / 运营流程
- 没有任何商业化通道

---

## 1. 产品三条线

> 同一个产品矩阵，按目标客户分线发展。技术栈共享，差异在功能门控。

| 线 | 客户 | 核心场景 | 收费 |
|---|---|---|---|
| **C 端** | 个人学生 / 自学者 | 闯关 / 副本 / 排行榜 | Freemium：免费基础 + Pro 订阅（导师答疑、专属副本） |
| **B 端院校** | 高职 / 高校 / K-12 培训机构 | 教师建班、布置作业、班级进度、错题分析 | 按学生人数订阅 ¥X/年；私有化部署高客单 |
| **B2B2C 贴牌** | 培训机构 | 自有品牌 + 自制内容 + 学员管理 | License + 营收分成 |

**主战场是院校线**——教育 SaaS 才有可持续 ARR；C 端做品牌与流量，B2B2C 做长尾。

---

## 2. 业务能力路线（P0 / P1 / P2）

### P0 — 让产品真正能用（4-6 周内）
- **角色与权限**：学生 / 教师 / 学校管理员 / 平台管理员；班级隔离
- **教师后台**：建班、邀请学生（链接/二维码）、布置作业、查看完成度
- **作业系统**：教师指定关卡/副本范围 → 学生限时提交 → 自动批改 + 教师补充评语
- **数据看板（基础版）**：班级进度热力图、错题分布、个人雷达
- **账号体系**：邮箱验证、密码重置、第三方登录（Google / 微信扫码）
- **错题集 + 复习推送**：基于遗忘曲线
- **国际化**：i18n 中英双语骨架

### P1 — 交互与智能化（Q2-Q3）
- **实时 PvP / 组队副本**：WebSocket，房间制
- **AI 助教**：接入 Claude/DeepSeek，错题讲解 / 个性化学习计划生成 / 自然语言出题
- **UGC Workshop**：学生 / 教师可自制小游戏关卡，社区评分
- **流失预警**：学习行为模型预测，教师收到提示
- **移动端**：PWA 优先，跑通后再做 React Native

### P2 — 生态（Q4+）
- **开放 API / SDK**：第三方题库 / LMS 系统接入（LTI 1.3）
- **内容市场**：教师上架课程，平台抽成
- **学习社区**：论坛 / 笔记 / Code review

---

## 3. 技术架构升级路线

### 当前 → 企业级（演进式，不大爆炸）

| 维度 | 当前 | 中期 | 长期 |
|---|---|---|---|
| 应用 | 单 Django monolith | **模块化 monolith**（按 domain 划分 app，service 层硬隔离） | 按域拆微服务（auth / battle / analytics 优先拆） |
| DB | SQLite | **PostgreSQL** + Redis | + ClickHouse（埋点）+ Meilisearch（搜索） |
| 渲染 | Django 模板 | 保留模板 + **DRF API + Next.js 双跑** | Next.js 全量，模板仅留 admin |
| 任务 | 同步 | **Celery + Redis**（徽章 / 推送 / 排行榜重算） | + Celery Beat 定时 |
| 部署 | runserver | **Docker + docker-compose + Nginx** | K8s + Argo CD |
| 监控 | print | **Sentry + 结构化 JSON log** | + Prometheus + OpenTelemetry |

### 域驱动模块切分（即可开始）

把当前 `learning/` app 拆成多个明确边界的子 app：

```
apps/
├── identity/       # User, Profile, School, Class, Role, OAuth
├── content/        # CoursePath, Module, Lesson, QuestionBank
├── battle/         # Dungeon, Stage, Skill, BattleEngine（已有，迁移过来）
├── progress/       # XP, Level, Badge, LessonProgress, DungeonProgress
├── assignment/     # Homework, Submission, Grading
├── analytics/      # Event, Aggregation
├── notify/         # Email, InApp, Push
└── billing/        # Subscription, Order, Invoice（P1 引入）
```

每个 app 暴露 **services.py** 作为对外契约，view / 其它 app 都通过 service 调用，**禁止跨 app 直接 ORM 查询**。这条规则是后续拆服务的前提。

### 数据分层

- **OLTP**：PostgreSQL，主键短 UUID，关键表分区（如 `BattleLog` 按月分区）
- **缓存**：
  - 会话 / CSRF：Redis
  - 排行榜：Redis Sorted Set（替代 `ORDER BY total_xp LIMIT 50`）
  - 副本进度热数据：Redis Hash + WAL 落 PG
- **OLAP**：ClickHouse — 学习行为埋点（每天千万级事件）
- **对象存储**：S3 兼容（MinIO 自建 / 阿里云 OSS）— 头像 / 教师课件 / 题目附件
- **搜索**：Meilisearch — 关卡 / 课程 / 学生模糊搜索

### 安全与合规

- **认证**：OAuth2 + JWT（access 短 + refresh 长），社交登录走 PKCE
- **授权**：django-guardian 或 casbin，按 `(user, action, object)` RBAC + 行级隔离
- **审计**：`django-simple-history` 给关键模型上版本（作业 / 学生进度 / 计费）
- **数据**：用户可导出 / 删除自己的数据（GDPR / 个人信息保护法）
- **K-12 合规**：未成年人模式（隐藏排行榜、限制聊天、家长授权）
- **限流**：django-ratelimit + Cloudflare WAF

---

## 4. 工程化基础设施

### 代码质量护栏（第一周就做）
- `ruff` — lint + format（替代 black/flake8/isort 三件套）
- `mypy + django-stubs` — 渐进式类型，从 `services/` 开始 strict
- `pytest-django` — service 层 100%、view 50%、整体 70%
- `pre-commit` — ruff / mypy / commitlint
- `coverage` 报告进 PR comment

### CI/CD（GitHub Actions）

```
PR        → lint + test + build image
main      → 部署 staging（Argo CD watch）
tag v*    → 部署 production（手动 approval）
```

### 监控四件套
- **Error**：Sentry（前后端共用）
- **APM**：OpenTelemetry → Tempo（trace）+ Loki（log）+ Prometheus（metric）
- **看板**：Grafana 一个面板看 QPS / p95 / DB 慢查询 / Celery queue 深度
- **告警**：飞书 / 钉钉机器人 + PagerDuty（夜间值班）

---

## 5. 数据与增长

### 埋点规范
所有关键事件**先定义后实现**，schema 进 git，自动校验：

```jsonc
{
  "event": "lesson.completed",
  "user_id": "...",
  "lesson_id": "...",
  "score": 100,
  "time_spent_sec": 245,
  "from": "dashboard|path|search"
}
```

### 三层看板
- **学生**：成长轨迹、知识点雷达、推荐下一关
- **教师**：班级热力图、错题分布、流失预警名单
- **运营**：DAU/WAU/MAU、新用户漏斗、付费转化、NPS

### 推荐与个性化
- 协同过滤（基础）：相似学生学了什么
- 知识图谱：题目 - 知识点 - 路径，根据弱点推关卡
- LLM：错题讲解、自然语言生成学习计划

---

## 6. 商业模式

### 院校 SaaS 定价（建议起步）
| 套餐 | 学生数 | 价格 | 功能 |
|---|---|---|---|
| Free | ≤30 | ¥0 | 1 个班、基础看板 |
| Standard | ≤300 | ¥99/学生/年 | 多班级、作业、错题 |
| Pro | ≤3000 | ¥149/学生/年 | + AI 助教、UGC、API |
| Enterprise | 不限 | 谈 | 私有化、SSO、SLA |

### 个人订阅
- 免费：基础路径 + 副本
- Pro ¥38/月 / ¥298/年：高级副本、AI 助教、无广告

### 增长引擎
- **邀请机制**：邀请 1 人送 XP/道具，B 端送学生席位
- **教师创作激励**：上架课程，按学生消费分成 70/30
- **SEO**：题目库 / 知识点页 / 学生作品页生成静态 SEO 页（内容市场副产品）
- **学校 case study**：1-2 个标杆学校做白皮书 → 同省同类学校批量复制

---

## 7. 团队与流程（建议）

**起步配置**
- 全栈 × 2（其中 1 个偏后端 / DevOps）
- 前端 × 1
- 教研 / 内容运营 × 1（**最重要的非技术岗位**）
- 设计 × 0.5（外包亦可）
- 产品 × 1（创始人兼）

**节奏**
- 双周 sprint：周一 planning + 周五 demo
- 月度回顾 + 季度 OKR
- ADR（架构决策记录）放 `docs/adr/`，每个重要决策一篇

---

## 8. 季度路线图

### Q1 · 可用化（B 端 MVP）✅
- [x] 角色 + 班级 + 权限隔离
- [x] 教师后台 + 作业系统
- [x] 迁移 PostgreSQL，加索引
- [x] Docker + docker-compose 部署
- [x] GitHub Actions CI（lint + test）
- [x] Sentry 接入
- [x] 邮箱验证 + 密码重置
- 🎯 **里程碑**：拿下 1 所合作学校试点

### Q2 · 体验与智能化
- [ ] DRF API 化，Next.js 前端落地
- [ ] Celery + Redis（异步徽章/推送/排行榜）
- [ ] WebSocket 实时对战
- [ ] 埋点 SDK + ClickHouse 基础看板
- [ ] AI 助教 v1（错题讲解）
- [ ] PWA
- 🎯 **里程碑**：MAU 1 万 / DAU 2 千

### Q3 · 商业化
- [ ] 多租户（学校隔离）
- [ ] 订阅计费（Stripe + 微信支付 + 对公开票）
- [ ] 内容市场 alpha
- [ ] React Native 移动端
- [ ] K8s 部署 + 性能压测
- 🎯 **里程碑**：3 所付费学校 + 首批 Pro 订阅

### Q4 · 生态
- [ ] LTI 1.3 接入 LMS
- [ ] 个性化推荐 v1
- [ ] 出海试水（英语版）
- [ ] SOC2 / 等保 2.0 三级准备
- 🎯 **里程碑**：ARR 100 万 / 进入下一轮融资节奏

---

## 9. 风险与对冲

| 风险 | 等级 | 对冲 |
|---|---|---|
| **内容质量是命门** | 高 | 第一周开始建教研 SOP；标杆学校共建课程 |
| **B 端销售周期 6-12 月** | 高 | 同时做 C 端品牌 + 免费版渗透到老师手里 |
| **AI 调用成本不可控** | 中 | 缓存 + token 限额 + 小模型 fallback；让 Pro 用户付费消化 |
| **K-12 合规雷区** | 中 | 未成年模式 / 家长授权 / 数据本地化 |
| **单技术栈被锁死** | 低 | 模块化 monolith 保留拆服务的可能性 |
| **创始人精力分散** | 高 | 教研外包 + 关键岗位 1-2 人就够，先专一 B 端 |

---

## 10. 立即可做的"明天就能动手"清单

如果你只能挑 5 件事这周做，按 ROI 排序：

1. **仓库结构重构**：把 `learning/` 拆成 `apps/identity` + `apps/content` + `apps/battle` + `apps/progress`，service 层硬隔离 — 后续所有事情的前提
2. **PostgreSQL + Docker Compose**：本地与生产一致，告别 SQLite
3. **GitHub Actions CI**：哪怕只有 `python manage.py check` + `pytest` 也立 baseline
4. **Sentry**：5 分钟配好，省掉一辈子的 debug 痛
5. **教师 / 班级模型 + 简单后台**：B 端故事必须从这里开始

---

## 文档维护

- 每季度末 review 一次本文档，调整下一季度章节
- 重大架构变更先写 ADR：`docs/adr/NNNN-title.md`
- 路线图勾掉的项目移到 `docs/CHANGELOG.md`
- 商业指标进展不写在这里，单独维护内部仪表盘
