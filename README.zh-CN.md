<h1 align="center">PDA 无纸化设备巡检系统</h1>

<p align="center"><a href="README.md">English</a> · <strong>简体中文</strong></p>
<p align="center"><strong>扫描设备码 → 核对读数 → 提交巡检 → 跟进异常</strong></p>

面向内网的设备巡检系统。巡检员用 Android PDA 扫码，系统按设备、工序和当前生产项目加载检查项与标准。管理人员在 Web 端安排巡检、跟进异常，并按设备追溯每次检查。

![管理端对比计划与实际巡检进度，并按工序展示完成率](docs/preview/showcase/01-Dashboard.png)

*界面使用演示数据，恢复测试在本地环境完成。*

## 📋 核心功能

- **现场巡检** · 支持拍照和离线语音输入。断网时可继续填写已打开的表单，联网后提交并查询回执。

![Android PDA 扫码、离线语音填报与气压超限提示](docs/preview/showcase/02-Android.png)

- **计划与漏检** · 按班次生成任务，优先显示漏检设备。重复巡检分别留档，任务完成数只计一次。
- **模板与标准** · 按工序维护基础模板，按项目调整标准。每次提交保留当时的标准和版本。
- **异常与报表** · 自动标记超限项，记录处理说明和更正历史，支持按月导出设备巡检明细。

![按班次安排巡检，复核超限读数并填写处理说明](docs/preview/showcase/03-Workflow.png)

<details>
<summary>查看更多界面 · 模拟填报、巡检计划与设备月表</summary>

![模拟填报时，设备气压为 0.68 MPa，系统标出超出上限 0.60 MPa 的读数。](docs/preview/entry.png)

*模拟填报时，设备气压为 0.68 MPa，系统标出超出上限 0.60 MPa 的读数。*

**按班次安排巡检任务**

![按班次安排巡检任务](docs/preview/plans.png)

**设备月度巡检记录**

![设备月度巡检记录](docs/preview/records.png)

</details>

## 🧩 技术架构

![Android 与 React 管理端共用 FastAPI 服务和 PostgreSQL 数据库。本地恢复演练还原了 2,064 条测试记录。](docs/preview/showcase/04-Architecture.png)

| 组件 | 技术 | 职责 |
| --- | --- | --- |
| Web 管理端 | React、TypeScript、Vite | 台账、模板、计划和报表 |
| Android PDA | Kotlin、Jetpack Compose、Vosk | 扫码、填报、草稿和本地语音识别 |
| API 服务 | Python、FastAPI、SQLAlchemy | 统一校验权限、判定异常、生成回执 |
| 数据存储 | PostgreSQL、Alembic | 保存记录、附件和审计日志，管理数据库迁移 |

## 🚀 本地启动（Windows）

安装 **Python 3.13**、**uv** 和 **Node.js 24**，在项目根目录打开 PowerShell。

```powershell
uv sync --frozen --python 3.13
npm.cmd ci
npm.cmd run build
Copy-Item node_modules/@fontsource/source-serif-4/LICENSE dist/Source-Serif-LICENSE.txt
.\.venv\Scripts\python.exe local.py serve
```

首次启动会创建本地数据库并加载演示数据。打开[管理端](http://127.0.0.1:8126)，使用 `admin` 登录。初始密码见本机 `.local/development-accounts.json`，请勿分享该文件。

## 🐧 内网部署（Linux）

> [!IMPORTANT]
> 仓库中的 Compose 配置仅用于隔离验证。上线前请在目标服务器和 PDA 真机上完成验收。

1. **构建镜像**。在项目根目录执行以下命令。

   ```sh
   docker build --target release -t paperless-inspection:release .
   ```

2. **配置环境**。为迁移和应用容器设置 `INSPECTION_ENV=production`，通过 `INSPECTION_URL` 注入独立 PostgreSQL 连接串（`postgresql+psycopg`）。将 `INSPECTION_QR_BASE` 设为内网 HTTPS 根地址。
3. **初始化数据库**。单独执行 `alembic upgrade head`。仅首次安装到空库时，交互执行 `python -m backend.first_admin W1 一车间 admin 管理员`，按提示设置口令。
4. **验证接入**。启动应用容器，将 HTTPS 入口反向代理至容器端口 `8000`。检查 `/healthz`，登录后绑定 PDA，验证扫码和提交。

## 📚 指南与模板

[PDA 构建与接入](docs/android.md) · [管理手册](docs/admin.md) · [Excel 导入模板](docs/import-templates/) · [部署与回退](docs/deployment.md) · [备份与恢复](docs/recovery.md)

**源码导航** · [PDA 扫码与录入](android/) · [巡检接口与排程](backend/) · [Web 管理端](web/) · [测试说明](tests/)
