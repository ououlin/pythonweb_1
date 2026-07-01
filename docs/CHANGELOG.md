# Changelog

All notable changes to this project will be documented in this file.

---

## [Unreleased]

### Q2 · 体验与智能化（进行中）

- DRF API 化，Next.js 前端落地
- Celery + Redis（异步徽章/推送/排行榜）
- WebSocket 实时对战
- 埋点 SDK + ClickHouse 基础看板
- AI 助教 v1（错题讲解）
- PWA

---

## [Q1] · 可用化（已完成）

### 角色与权限

- ✅ 教师角色 + TeacherProfile 模型
- ✅ 班级系统（Classroom + ClassEnrollment）
- ✅ 邀请码机制（8 位 base32，唯一约束）
- ✅ `@teacher_required` / `@is_teacher` 权限装饰器
- ✅ 教师注册独立流程（含邮箱验证 + 限流）

### 教师后台

- ✅ 教师工作台 `/teacher/`
- ✅ 班级创建 / 详情 / 成员管理
- ✅ 作业系统（布置 / 提交 / 自动批改 / 手动评分）
- ✅ 班级完成率看板

### 基础设施

- ✅ PostgreSQL 迁移 + 22 个性能索引
- ✅ Docker + docker-compose 部署（web/db/redis）
- ✅ GitHub Actions CI（ruff + pytest + coverage）
- ✅ Sentry 接入
- ✅ 邮箱验证 + 密码重置

### 前端优化

- ✅ 7 种动态小游戏（答题/打字竞速/记忆翻牌/代码排序/数学速算/反应点击/躲避障碍）
- ✅ 暗黑模式（一键切换 + localStorage 持久化）
- ✅ 按钮/卡片微动效 + XP/Lv 视觉强化
- ✅ 骨架屏 / 加载动画 / 锁定空状态
- ✅ 游戏音效开关（Web Audio API）

---

## [Initial] · 基础版本

- Django 5 单体应用
- AI 学习路径系统（路径/模块/关卡）
- 副本战斗引擎
- 学生账号系统
- 基础前端（模板渲染）
