---
id: va-adr-004-docker
type: adr
status: accepted
created: 2026-07-14
updated: 2026-07-14
tags: [voice-agent, adr, docker, deployment]
aliases: []
---

# ADR-004 - 云端使用 Docker，本地按需

上级：[[MOC - 工程架构]]

## 背景

当前本机已有可用 conda 环境。未来需要把后端部署到支持 WebSocket 的云平台，并保证依赖和启动方式一致。

## 决策

本地开发不强制容器化，继续支持 conda。云端后端使用 Docker 镜像交付；本地引入 PostgreSQL 时可用 Docker Compose 单独管理基础设施。

## 理由

- 不破坏当前顺畅的本机语音调试；
- 云端获得可复现运行环境、健康检查和标准发布单元；
- 不为 PoC 提前引入完整容器编排。

## 代价

- 需要维护 conda 与 Docker 两条环境路径；
- 镜像构建必须正确处理系统依赖和非 root 权限；
- Docker 本身不解决数据库、Secret、日志、WebSocket 超时和扩缩容问题。

## 相关文档

- [[技术选型与云端架构]]
- [[云端部署 Runbook]]
