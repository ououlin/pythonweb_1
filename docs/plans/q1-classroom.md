# Q1 实施 Plan：角色 + 班级 + 教师后台

> 来源：[`docs/ROADMAP.md`](../ROADMAP.md) Q1 milestone 拆解。
>
> 目的：B 端 MVP 第一批可交付的具体执行计划，按 sprint 推进，每个 sprint ~3 工作日。

---

## 目标与验收

**目标**：4-6 周内交付一个能让 **1 所合作学校真正上手** 的 B 端 MVP。教师能建班、邀请学生、布置作业、看进度；现有 C 端学生功能完全不破坏、数据不丢。

**验收标准**

1. 教师能用独立流程注册（区别于学生），登录后进入教师专属面板
2. 教师建班 → 自动生成邀请码 → 学生用邀请码 / 二维码加入
3. 教师布置作业（指定关卡列表 + 截止时间），学生 dashboard 看到 pending
4. 学生完成关卡自动算作作业进度，教师看到班级完成率
5. 现有所有"裸奔"C 端学生（非班级成员）行为完全不变

---

## 数据模型

### 新增表

**School**（学校 / 机构）

| 字段 | 类型 | 说明 |
|---|---|---|
| id | PK | |
| name | varchar(120) | |
| code | slug 唯一 | 现有数据全部挂在 `default` |
| domain | varchar(120) 可空 | 邮箱后缀，做学校自动识别 |
| created_at, is_active | | |

**Classroom**（班级，避开 Python `class` 关键字）

| 字段 | 类型 | 说明 |
|---|---|---|
| id, name | | |
| school_id | FK | |
| invite_code | varchar(8) 唯一 | base32，自动生成 |
| description, color_theme | | |
| created_by | FK User | 创建教师 |
| created_at, archived_at | | 软删 |

**Membership**（User ↔ Classroom 多对多带角色）

| 字段 | 类型 |
|---|---|
| classroom_id, user_id | FK |
| role | `student` / `teacher` / `assistant` |
| joined_at, removed_at | 软删 |
| UniqueConstraint(classroom, user) | |

### 改造现有

**StudentProfile → UserProfile**（重命名 + 扩展）

- 新增 `role`：`student` / `teacher` / `school_admin` / `platform_admin`
- 新增 `default_school`：FK School，nullable
- 保留所有现有字段（nickname、level、total_xp 等）
- 数据迁移：现有所有 row 设 `role='student'`、`default_school=default`

**核心约束**：第一阶段不引入"班级私有内容"——CoursePath/Lesson/Dungeon 仍是全平台共享。教师只是"指定哪些现成内容 + 截止时间 + 班级范围"。这是个简化决策，但能让 Q1 的范围可控。

### 作业三件套

**Assignment** — id, classroom_id, created_by, title, description, type(`lesson`/`dungeon`/`mixed`), start_at, due_at, is_active

**AssignmentTarget** — assignment_id, target_type, target_id, order（用 type+id 而非 GenericFK，简单直接）

**Submission** — assignment_id, student_id, target_id, completed_at, score。UniqueConstraint(assignment, student, target)

---

## 权限矩阵

| 资源 / 动作 | 学生 | 教师 | 学校管理员 | 平台管理员 |
|---|---|---|---|---|
| 看自己加入的班级 | ✓ | — | — | — |
| 看自己创建/任教的班级 | — | ✓ | — | — |
| 看学校所有班级 | — | — | ✓ | ✓ |
| 建班 / 改班 / 归档 | ✗ | ✓ 仅自己建的 | ✓ | ✓ |
| 邀请 / 移除学生 | ✗ | ✓ 自己班 | ✓ | ✓ |
| 布置作业 / 看完成率 | ✗ | ✓ 自己班 | ✓ | ✓ |
| 用邀请码加入班级 | ✓ | ✗ | ✗ | ✗ |
| 完成作业 | ✓ | ✗ | ✗ | ✗ |

实现：`learning/permissions.py` 提供 `is_teacher_of(user, classroom)` / `is_student_of(user, classroom)` 工具函数 + `@teacher_required` / `@classroom_teacher_required` 装饰器。集中处理，禁止 view 内手写 if 判断。

---

## 路由规划

### 学生端（保留 + 新增）

现有 `/`、`/dashboard/`、`/paths/`、`/dungeons/...`、`/leaderboard/`、`/profile/` **完全不变**。

新增：

```
GET  /classrooms/               我的班级列表
GET  /classrooms/<id>/          班级详情（roster + 班级排名 + 公告）
GET  /assignments/              我的作业（pending + 历史）
GET  /assignments/<id>/         作业详情（要做的关卡 + 个人进度）
GET  /join/<code>/              加入班级确认页
POST /join/<code>/              实际加入
```

### 教师端（新前缀 `/teacher/`）

```
GET  /teacher/                                    教师 dashboard
GET  /teacher/classrooms/                         班级列表
GET  /teacher/classrooms/new/                     新建班级表单
POST /teacher/classrooms/new/
GET  /teacher/classrooms/<id>/                    班级详情（roster + 看板 + 作业列表）
GET  /teacher/classrooms/<id>/students/           学员管理
POST /teacher/classrooms/<id>/students/<uid>/remove/
GET  /teacher/classrooms/<id>/assignments/new/    布置作业
POST /teacher/classrooms/<id>/assignments/new/
GET  /teacher/classrooms/<id>/assignments/<aid>/  作业详情（按学生看完成情况）
POST /teacher/classrooms/<id>/assignments/<aid>/archive/
```

### 注册

- `/register/` 现有学生注册保留
- `/register/teacher/` 新增教师注册（含学校选择 / 创建）

---

## 5 个 Sprint（每个约 3 工作日）

### Sprint 1 · 数据模型 + 迁移（基础）

- [ ] 新增模型：School / Classroom / Membership（先在 `learning/models.py` 内，下个版本再拆 app）
- [ ] StudentProfile → UserProfile：rename + 加 `role` / `default_school`
- [ ] Data migration：建 default School、所有现有 profile.role='student' / default_school=default
- [ ] Admin 注册新模型，list_filter / search_fields 全配齐
- [ ] 工具函数：`get_or_create_profile`、`is_teacher_of`、`is_student_of`、`generate_invite_code`
- [ ] 单元测试：profile 创建、邀请码唯一、membership 防重复

✅ **Deliverable**：现有所有页面行为零变化，admin 能看到 4 个新模型

### Sprint 2 · 权限层 + 教师注册

- [ ] `learning/permissions.py`：装饰器 `teacher_required` / `classroom_teacher_required(classroom_id)`
- [ ] 教师注册 `/register/teacher/`：表单含"学校（选已有 / 新建）"
- [ ] 教师注册原子事务：创建 User + UserProfile(role='teacher') + School（如新建）
- [ ] `/teacher/` 占位 dashboard（"未建班级"空状态）
- [ ] 测试：student 访问 `/teacher/` → 403；teacher 访问别人班级 → 403

✅ **Deliverable**：能注册教师账号，进入 `/teacher/` 看到空 dashboard

### Sprint 3 · 教师后台 UI

- [ ] `templates/teacher/base.html`：深色顶栏 + 教师专属菜单（与学生版区分）
- [ ] 教师 dashboard：班级卡片 grid + "新建班级" CTA + 学生总数 / 活跃班级统计
- [ ] 新建班级表单：name + description + color_theme，自动 `generate_invite_code()`
- [ ] 班级详情页：
  - 顶部：邀请链接 + 复制按钮 + 邀请码（大字号显示）
  - 中部：roster 表格（昵称、Lv、累计 XP、最近活跃、移除按钮）
  - 底部：班级看板（平均 XP、完成率、活跃度热力 — 第一版用简单聚合）
- [ ] 学员管理：软删除（`removed_at`）+ 误操作可回滚

✅ **Deliverable**：教师能完整跑通"建班 → 看 roster → 复制邀请链接"

### Sprint 4 · 作业系统

- [ ] 模型：Assignment / AssignmentTarget / Submission + admin 注册
- [ ] `learning/services/assignment.py`：
  - `create_assignment(teacher, classroom, title, targets, due_at)`
  - `list_pending(student)`：过滤 active 且未过期 + 未完成
  - `record_submission(student, target_type, target_id)`：检查该 student 在此 target 上的活跃 assignment，写入 Submission（幂等）
  - `assignment_progress(assignment)`：每个学生完成数 / 总目标数
- [ ] 在 `complete_lesson_for_student` 末尾调用 `record_submission(student, 'lesson', lesson.id)`
- [ ] 在 `submit_game_result` 通关 dungeon 时调用 `record_submission(student, 'dungeon', dungeon.id)`
- [ ] 教师 UI：布置作业页面（lesson 多选 picker + dungeon 多选 picker + datetime due_at）
- [ ] 教师 UI：作业详情（按学生展示进度条 / 完成度色块矩阵）
- [ ] 学生 UI：`/assignments/` + dashboard 顶部 pending tag

✅ **Deliverable**：教师布置 → 学生完成关卡 → 教师页面完成率 +1，全链路通

### Sprint 5 · 学生加入 + 收尾

- [ ] `/join/<code>/` GET 显示班级名 / 教师名 + 加入按钮，POST 写入 Membership
- [ ] 防重复加入 + 已是其他班学生的处理（允许多班）
- [ ] 学生 `/classrooms/` 我的班级 + 班级详情（roster + 班内 XP 排名）
- [ ] 邀请码二维码：`qrcode` 库生成 SVG inline，教师班级页和邀请页都展示
- [ ] E2E 手测脚本（Playwright 可选 / 先用 Django Client）：
  - 教师注册 → 建班 → 复制邀请链接
  - 学生用邀请链接加入 → dashboard 看到 pending
  - 学生完成关卡 → 教师看到完成率上涨
- [ ] 更新 README、勾掉 ROADMAP Q1 对应项、更新 CHANGELOG

✅ **Deliverable**：1 所学校可以试点，B 端 MVP 闭环

---

## 数据迁移策略（关键不能丢数据）

**迁移分三步走，每步可独立回滚：**

```
Step 1 (schema): 加新表 School / Classroom / Membership
                 加 UserProfile.role / default_school 字段（默认值兜底）
Step 2 (data):   创建 default School；
                 UPDATE StudentProfile SET default_school = default School;
Step 3 (rename): RenameModel: StudentProfile → UserProfile
                 db_table 保持原名（避免外键级联问题）
```

**保护措施**：

- Step 2 是 RunPython data migration，单独一个文件
- 上线前在 staging 跑全套迁移并对比 row count
- 每个 model 的 `__str__` 加 unit test，避免 rename 后 admin 显示崩
- 回滚预案：写 reverse migration，5 分钟内可恢复

---

## 测试计划

| 层级 | 文件 | 关键 case |
|---|---|---|
| **单元** | `test_identity.py` | profile 创建、邀请码唯一性（10000 次循环冲突率）、Membership 防重复 |
| **单元** | `test_permissions.py` | 8 条权限矩阵全反向覆盖（应通过 / 应拒绝） |
| **单元** | `test_assignment_service.py` | 派发→完成→进度；过期作业不收新提交；同一 target 完成两次幂等 |
| **集成** | `test_teacher_flow.py` | 教师建班 → 学生加入 → 派发 → 完成 → 看完成率（Django Client） |
| **集成** | `test_migration.py` | 模拟 5 个旧 StudentProfile，跑全套迁移，验证字段 / 外键完整 |
| **E2E** | Sprint 5 手测 | 真实邮箱注册 + 二维码扫码加入 |

测试覆盖率 target：services 层 > 90%，view 层 > 60%。

---

## 风险与对冲

| 风险 | 等级 | 对冲 |
|---|---|---|
| StudentProfile rename 破坏现有外键 | **高** | 用 `RenameModel` 保留 db_table；staging 全量演练；rollback 脚本备好 |
| 权限边界漏判（学生看到别班数据） | **高** | 权限矩阵 8 格全 pytest 反向覆盖；view 强制走装饰器，严禁手写 if |
| 作业完成判定时机模糊（开始前已完成的算不算？） | 中 | 默认"作业 start_at 之后的完成才记录"；提供「追溯历史」选项给教师勾选 |
| 邀请码碰撞 | 低 | 8 位 base32 ≈ 1 万亿组合，重试 + DB 唯一约束 |
| 教师后台风格不一致 | 低 | 复用现有 design system，只换顶栏色调 |
| 作业 picker 卡顿（关卡多） | 中 | 服务端搜索 + 分页；前端用简单 select2 / Alpine.js，不引入大框架 |

---

## Q1 范围外（明确不做）

避免边界蔓延，下列 Q2 才做：

- ❌ 班级私有内容 / 教师自制题目
- ❌ 多教师协作 / 助教精细权限
- ❌ 实时聊天 / 公告推送
- ❌ 作业评分加权计入排行榜
- ❌ 私有化部署 / SSO（Q3）
- ❌ 订阅计费（Q3）
- ❌ 移动端 App（Q2 PWA / Q3 RN）

---

## 与现有代码的接触面

为方便后续 review，预估改动范围：

| 文件 | 改动 |
|---|---|
| `learning/models.py` | +200 行（4 个新模型 + UserProfile rename） |
| `learning/migrations/` | +3 个 migration 文件 |
| `learning/services.py` | rename `get_or_create_student` → 兼容 alias |
| `learning/services/assignment.py` | 新增（~150 行） |
| `learning/permissions.py` | 新增（~80 行） |
| `learning/views.py` | 拆成 `views/student.py` + `views/teacher.py`（+~400 行 teacher） |
| `learning/urls.py` | 新增 ~12 个 route |
| `learning/admin.py` | 注册 4 个新模型 |
| `templates/teacher/*` | 新增 ~6 个模板 |
| `templates/learning/dashboard.html` | 加 pending assignments 区块 |
| `templates/learning/classrooms.html`, `assignments.html` | 新增 |
| `static/learning/css/style.css` | 加 teacher 主题色 + classroom 卡片样式 |
| `tests/` | 新增 4 个 test 文件 |

总改动约 1500-2000 行新增 / 200 行修改。

---

## 执行追踪

每完成一个 sprint，把对应 checkbox 勾掉，并在下方写一行 retro：

### Sprint Retro
- Sprint 1 retro: _待开始_
- Sprint 2 retro: _待开始_
- Sprint 3 retro: _待开始_
- Sprint 4 retro: _待开始_
- Sprint 5 retro: _待开始_

完成全部 5 个 sprint 后，把这份文档移到 `docs/plans/done/q1-classroom.md`，并在 `docs/ROADMAP.md` 勾掉 Q1 对应项 + 在 `docs/CHANGELOG.md` 写一段总结。
