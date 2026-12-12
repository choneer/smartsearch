---
kind: issue
title: "Cloudflare Clef 可选决策后端"
type: ff
status: closed
created: 2026-12-12
---

# Cloudflare Clef 可选决策后端

原有客户端只支持 TypeSafe 的 /systemone 请求，无法直接调用 Cloudflare 的 /ai/run。

- 改动：在 jev.py 增加请求与响应转换，注册配置字段，更新诊断、桌面元数据和中英文文档。
- codestable：JEV 选路模式新增显式选择的 Cloudflare 决策后端。TypeSafe 保持默认。Clef 使用独立令牌和固定的 Workers AI 端点，沿用现有判断阈值、用量统计和本地回退策略。独立汇总模型不受影响。
- 验证：全量 pytest 1505 项通过、18 项跳过。四款 Clef 均通过远程选路、回答检查、过滤和评估调用。Windows 独立包通过初始化和退出检查，Flash 完成一次真实搜索的选路与回答校验。未在 macOS 上运行。
