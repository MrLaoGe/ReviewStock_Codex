# 小蟹 3.0 实施说明

## 当前实现范围

本轮实现的是 3.0 可运行底座：

- FastAPI 后端。
- React 工作台前端。
- SQLite/MySQL 配置预留。
- 数据可得性审计矩阵。
- 自动任务中心骨架。
- 旧日内 T JSON 兼容读取。
- Skill 蓝图扫描。
- 桌面提醒接口。
- 新机器部署脚本。

## 未直接完成的部分

以下能力已经预留接口和页面，但需要在后续阶段继续接入真实业务算法：

- 知兔、easyquotation、Ashare、akshare、adata 的正式适配器。
- 盘中热力图真实数据。
- 资金流实时监控。
- 交割单 OCR/表格导入。
- 做 T 收益口径完整重构。
- Windows Toast 的稳定打包依赖。
- 自动调度器常驻执行。

## 启动

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\bootstrap.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\start-xiaoxie.ps1
```

默认后端：`http://127.0.0.1:8130`

默认前端：`http://127.0.0.1:5173`
