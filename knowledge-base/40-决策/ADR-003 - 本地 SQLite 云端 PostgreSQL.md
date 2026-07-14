---
id: va-adr-003-storage
type: adr
status: accepted
created: 2026-07-14
updated: 2026-07-14
tags: [voice-agent, adr, sqlite, postgresql]
aliases: []
---

# ADR-003 - 本地 SQLite 云端 PostgreSQL

上级：[[MOC - 工程架构]]

## 背景

PoC 需要最少依赖地保存转写和工具事件；云端需要多实例并发、迁移、查询、备份和权限控制。

## 决策

本地 PoC 保持 SQLite。进入可分享的云端环境前迁移到 PostgreSQL，并使用 SQLAlchemy 2 和 Alembic 管理模型及迁移。

## 理由

- SQLite 对单机原型足够简单；
- PostgreSQL 更适合并发写入、多实例、索引、备份和分析；
- 分阶段引入，避免在模型体验尚未验证时增加运维负担。

## 代价

- 本地和云端存在两种数据库；
- SQL 必须保持可移植，测试需要覆盖 PostgreSQL；
- 迁移前要确定事件表、工具表和数据保留策略。

## 相关文档

- [[会话状态、数据与隐私]]
- [[技术选型与云端架构]]
