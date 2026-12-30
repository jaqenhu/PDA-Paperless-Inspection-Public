"""Build the Linux stack and smoke-test it in an isolated Compose project on Windows or Linux."""

import os
import secrets
import subprocess
import urllib.request
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
folder = Path(".local")
folder.mkdir(mode=0o700, exist_ok=True)
pwd = folder / "docker.password"
if not pwd.exists():
    with pwd.open("x") as f:
        f.write(secrets.token_urlsafe(36))
    if os.name == "posix":
        # Compose secrets use bind mounts. The parent remains private.
        folder.chmod(0o700)
        pwd.chmod(0o444)


def docker(*args, capture=False):
    return subprocess.run(
        ["docker", *args],
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    ).stdout


def compose(*args, **kwargs):
    return docker(
        "compose", "-p", "paperless-s6-verify", "-f", "compose.yaml", *args, **kwargs
    )


def fingerprint():
    return compose(
        "exec",
        "-T",
        "db",
        "psql",
        "-U",
        "verify",
        "-d",
        "inspection_verify",
        "-Atc",
        "select u.id,d.qr,t.version,(select count(*) from inspections),(select count(*) from revisions) from users u join devices d on d.workshop=u.workshop join templates t on t.workshop=u.workshop and t.process=d.process where u.login='verify' and d.code='CHECK-001'",
        capture=True,
    ).strip()


def probe():
    with urllib.request.urlopen("http://127.0.0.1:18126/healthz", timeout=8) as r:
        if r.status != 200:
            raise RuntimeError("Host health check failed")
    compose("exec", "-T", "app", "python", "verify_container.py")


if docker("info", "--format", "{{.OSType}}", capture=True).strip() != "linux":
    raise RuntimeError("A Linux container engine is required")
compose("config", "-q")
compose("up", "-d", "--build", "--wait", "--wait-timeout", "100")
probe()
before = fingerprint()
# Exercise a real database outage only on this dedicated verification project.
compose("stop", "db")
try:
    try:
        urllib.request.urlopen("http://127.0.0.1:18126/healthz", timeout=6)
    except OSError:
        print("PASS health detects database outage")
    else:
        raise RuntimeError("Database outage not detected")
finally:
    compose("up", "-d", "--wait", "--wait-timeout", "90", "db")
with urllib.request.urlopen("http://127.0.0.1:18126/healthz", timeout=10) as health:
    assert health.status == 200
print("PASS reconnect after DB restart")

compose("up", "-d", "--force-recreate", "--no-build", "--wait", "--wait-timeout", "100")
if not before or fingerprint() != before:
    raise RuntimeError("Verification database not preserved")
probe()
docker("build", "--target", "release", "-t", "paperless-inspection:s6", ".")
docker(
    "run",
    "--rm",
    "--network",
    "none",
    "paperless-inspection:s6",
    "python",
    "-c",
    "import pathlib,os; assert not list(pathlib.Path('dist/assets').glob('Simulator*.js')); assert os.getuid()!=0 and pathlib.Path('dist/index.html').exists() and not pathlib.Path('verify_container.py').exists() and not pathlib.Path('.local').exists() and not pathlib.Path('backend/demo.py').exists() and not pathlib.Path('backend/bootstrap.py').exists()",
)
compose("ps")
print("PASS Linux deployment, volume persistence, isolated release image")
