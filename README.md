<h1 align="center">Paperless Equipment Inspection</h1>

<p align="center"><strong>English</strong> · <a href="README.zh-CN.md">简体中文</a></p>
<p align="center"><strong>Scan the equipment code → Check readings → Submit → Review exceptions</strong></p>

Inspectors scan a QR code on an Android handheld (PDA) to load the checklist and limits for the equipment, process, and current project. Supervisors use the web console to schedule inspections, resolve exceptions, and review each machine’s history. Both clients connect to the same service on a private network.

![Web dashboard comparing planned and completed inspections by time and process](docs/preview/showcase/01-Dashboard.png)

*Screens use demo data. Recovery tests ran in a local environment.*

## 📋 Core features

- **Field inspections** · Attach photos or dictate readings with on-device speech recognition. If the network drops, continue filling in an open form, then submit and check the receipt after reconnecting.

![Android PDA with QR scanning, on-device voice input and pressure limit checks](docs/preview/showcase/02-Android.png)

- **Shift schedules** · See missed inspections first. Repeat checks create separate records but count only once toward the scheduled task.
- **Versioned checklists** · Define a base template per process and override limits by project. Each record keeps the standards and template version used at submission.
- **Exceptions and reports** · Flag out-of-range readings, document resolutions, track corrections, and export monthly records by machine.

![Shift scheduling and exception review with a required resolution note](docs/preview/showcase/03-Workflow.png)

<details>
<summary>More screens · Data entry, shift schedules and inspection history</summary>

![The web simulator flags a pressure reading of 0.68 MPa against a 0.60 MPa upper limit.](docs/preview/entry.png)

*The web simulator flags a pressure reading of 0.68 MPa against a 0.60 MPa upper limit.*

**Inspection schedule by shift**

![Inspection schedule by shift](docs/preview/plans.png)

**Monthly inspection history for one machine**

![Monthly inspection history for one machine](docs/preview/records.png)

</details>

## 🧩 Architecture

![Android and React clients share a FastAPI service backed by PostgreSQL. A local recovery test restored 2,064 test records.](docs/preview/showcase/04-Architecture.png)

| Component | Stack | Responsibilities |
| --- | --- | --- |
| Web console | React, TypeScript, Vite | Equipment registry, checklists, schedules, reports |
| Android PDA | Kotlin, Jetpack Compose, Vosk | Scanning, data entry, drafts, offline speech recognition |
| API | Python, FastAPI, SQLAlchemy | Access control, limit checks, submission receipts |
| Storage | PostgreSQL, Alembic | Inspection records, attachments, audit logs, schema migrations |

## 🚀 Run locally on Windows

Install **Python 3.13**, **uv**, and **Node.js 24**. Open PowerShell in the repository root.

```powershell
uv sync --frozen --python 3.13
npm.cmd ci
npm.cmd run build
Copy-Item node_modules/@fontsource/source-serif-4/LICENSE dist/Source-Serif-LICENSE.txt
.\.venv\Scripts\python.exe local.py serve
```

The first run creates a local database and loads sample data. Open the [web console](http://127.0.0.1:8126) and sign in as `admin`. The initial password is in `.local/development-accounts.json`. Keep this file private.

## 🐧 Deploy on Linux

> [!IMPORTANT]
> The included Compose configuration is for isolated testing only. Validate the release on the target server and a physical PDA before rollout.

1. **Build the release image** from the repository root.

   ```sh
   docker build --target release -t paperless-inspection:release .
   ```

2. **Configure the containers.** Set `INSPECTION_ENV=production` and supply a dedicated PostgreSQL connection string through `INSPECTION_URL` using the `postgresql+psycopg` driver. Set `INSPECTION_QR_BASE` to the internal HTTPS base URL.
3. **Initialize the database.** Run `alembic upgrade head` as a separate migration job. On a fresh installation only, run `python -m backend.first_admin W1 Workshop admin Administrator` interactively and enter the password when prompted.
4. **Verify access.** Start the application behind an HTTPS reverse proxy targeting container port `8000`. Check `/healthz`, pair a PDA, and submit a test inspection.

## 📚 Guides and templates

The guides and spreadsheet templates are in Simplified Chinese.

[Android setup](docs/android.md) · [Administration](docs/admin.md) · [Excel templates](docs/import-templates/) · [Deployment and rollback](docs/deployment.md) · [Backup and recovery](docs/recovery.md)

**Explore the code** · [Android scanner](android/) · [Inspection API](backend/) · [Web console](web/) · [Test suites](tests/)
