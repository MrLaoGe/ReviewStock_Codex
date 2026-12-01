# 小蟹3.0免安装换机

适用于 Windows 64位电脑。迁移包包含程序、Python、Node、已安装依赖、前端构建、配置和核心数据，不需要在目标电脑安装 Python、Node 或 npm。实时数据获取仍需网络和有效凭据。

## 新电脑使用

最直接的方式：完整解压 `XiaoXie3-Portable-Windows-x64.zip`，进入 `XiaoXie3-Portable` 文件夹，双击 `start-portable.bat`。保持窗口打开，按 Ctrl+C 停止。

若要在克隆的 GitHub 仓库中继续开发：先克隆最新仓库，再从迁移包内的 `XiaoXie3-Portable` 文件夹复制以下目录到仓库根目录下的同名位置：

- `portable/`：Python、Node和依赖。
- `config/`：个人配置及凭据。
- `runtime/`：行情、资金流和拥挤度等核心数据库与快照。
- `data/`：股票池、情绪和其他业务数据。
- `apps/frontend/dist/`：用于免安装运行的前端构建。

最终应存在 `仓库根目录/portable/python/python.exe`、`仓库根目录/runtime/xiaoxie3.sqlite3` 等路径，然后双击仓库根目录的 `start-portable.bat`。只把 ZIP 放在仓库里不会自动加载；不要多嵌套一层 `XiaoXie3-Portable`。

该快照配套的前端构建与打包时源码一致；以后改动前端源码时需重新构建 `apps/frontend/dist/`。

已排除旧日志、新闻、公告和历史报告。SQLite副本保留资金流、板块、自选股及提醒等数据，只在副本中清空新闻和任务日志记录；原始数据库不变。

## 2026-10-16迁移包

本机位置：`runtime/migration-20261016/XiaoXie3-Portable-Windows-x64.zip`。

压缩文件约5.55GiB，解压内容约38.62GiB，建议至少预留50GB空间。移动硬盘需支持大于4GB的单文件，如NTFS或exFAT。包内含个人API凭据，仅通过自己的移动硬盘或可信私有渠道传输，不上传GitHub。

校验值保存在同目录的 `SHA256.txt`。这次已核验数据库完整性和保留表行数，测试了独立路径下的包内运行环境、真实前后端和API代理，并验证了压缩包全部成员的CRC。

启动前关闭已有小蟹服务或释放8130、5173端口。启动器发现端口占用会退出，不会停止其他进程。

## 在旧电脑重新制作

使用已安装项目依赖的Python 3.11及以上版本，并确保Node在PATH中：

1. 构建前端：在 `apps/frontend/` 运行 `npm.cmd run build`。
2. 停止后端和其他数据库写入任务，再在仓库根目录运行：

   ```powershell
   python ops/scripts/build_portable.py --output runtime/migration-新日期
   ```

3. 副本完成后恢复原服务，使用副本中的Python、Node在独立路径测试依赖、页面和API。
4. 校验并压缩：

   ```powershell
   python ops/scripts/finalize_portable.py runtime/migration-新日期
   ```

输出目录必须是新目录。脚本只处理副本，不能在运行中的DuckDB文件上制作迁移包。压缩脚本校验数据库及压缩文件，独立启动测试仍需实际执行。
