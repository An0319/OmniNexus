"""准备随桌面壳分发的嵌入式 Python 运行时（构建期脚本，不入库产物）。

做三件事：
1. 下载固定版本的官方 Windows embeddable Python（核对 SHA-256）；
2. 解压到 desktop/src-tauri/resources/python；
3. 用 pip 按 desktop/requirements-runtime.txt 把纯二进制 wheel 装进
   Lib/site-packages，并写 runtime-manifest.json。

产物目录 desktop/src-tauri/resources/ 被 .gitignore 排除，由本脚本按需重建。
用法（仓库根）：
    python desktop/tools/prepare_runtime.py [--force]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESOURCES_DIR = ROOT / "desktop" / "src-tauri" / "resources"
RUNTIME_DIR = RESOURCES_DIR / "python"
REQUIREMENTS = ROOT / "desktop" / "requirements-runtime.txt"
MANIFEST = RESOURCES_DIR / "runtime-manifest.json"

PYTHON_VERSION = "3.12.10"
PYTHON_TAG = "312"
PYTHON_URL = (
    f"https://www.python.org/ftp/python/{PYTHON_VERSION}/"
    f"python-{PYTHON_VERSION}-embed-amd64.zip"
)
PYTHON_ZIP_SHA256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
PYTHON_EXE = "python.exe"
PTH_FILE = f"python{PYTHON_TAG}._pth"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_python_zip(dest: Path) -> None:
    if dest.is_file() and sha256_file(dest) == PYTHON_ZIP_SHA256:
        print(f"[runtime] 复用已校验安装包：{dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[runtime] 下载 {PYTHON_URL}")
    req = urllib.request.Request(PYTHON_URL, headers={"User-Agent": "OmniNexus-build"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        dest.write_bytes(resp.read())
    actual = sha256_file(dest)
    if actual != PYTHON_ZIP_SHA256:
        dest.unlink(missing_ok=True)
        raise SystemExit(
            f"嵌入式 Python 校验失败：期望 {PYTHON_ZIP_SHA256}，实际 {actual}"
        )
    print(f"[runtime] SHA-256 校验通过：{actual}")


def extract_runtime(zip_path: Path) -> None:
    if RUNTIME_DIR.exists():
        shutil.rmtree(RUNTIME_DIR)
    RUNTIME_DIR.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(RUNTIME_DIR)
    pth = RUNTIME_DIR / PTH_FILE
    pth.write_text(
        f"python{PYTHON_TAG}.zip\n.\nLib\\site-packages\nimport site\n",
        encoding="utf-8",
    )
    print(f"[runtime] 已解压到 {RUNTIME_DIR}")


def install_packages() -> None:
    site_packages = RUNTIME_DIR / "Lib" / "site-packages"
    if site_packages.exists():
        shutil.rmtree(site_packages)
    site_packages.mkdir(parents=True)
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-compile",
        "--upgrade",
        "--target",
        str(site_packages),
        "--platform",
        "win_amd64",
        "--python-version",
        "3.12",
        "--implementation",
        "cp",
        "--abi",
        "cp312",
        "--only-binary=:all:",
        "-r",
        str(REQUIREMENTS),
    ]
    print("[runtime] " + " ".join(cmd))
    subprocess.run(cmd, check=True)


def verify_runtime() -> dict:
    env = {
        "SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"),
        "PATH": "",
    }
    probe = (
        "import json, requests, pandas, numpy, ssl;"
        "print(json.dumps({"
        "'python': __import__('sys').version.split()[0],"
        "'requests': requests.__version__,"
        "'pandas': pandas.__version__,"
        "'numpy': numpy.__version__}))"
    )
    out = subprocess.run(
        [str(RUNTIME_DIR / PYTHON_EXE), "-c", probe],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if out.returncode != 0:
        raise SystemExit(
            f"随包运行时空载探测失败（退出码 {out.returncode}）：{out.stderr.strip()}"
        )
    versions = json.loads(out.stdout.strip())
    print(f"[runtime] 空 PATH 探测通过：{versions}")
    return versions


def write_manifest(versions: dict) -> None:
    manifest = {
        "python_version": PYTHON_VERSION,
        "python_zip_url": PYTHON_URL,
        "python_zip_sha256": PYTHON_ZIP_SHA256,
        "arch": "win_amd64",
        "requirements_file": str(REQUIREMENTS.relative_to(ROOT)).replace("\\", "/"),
        "requirements_sha256": sha256_file(REQUIREMENTS),
        "packages": versions,
    }
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"[runtime] manifest：{MANIFEST}")


def main() -> int:
    ap = argparse.ArgumentParser(description="准备随包嵌入式 Python 运行时")
    ap.add_argument("--force", action="store_true", help="忽略已有目录，完全重建")
    args = ap.parse_args()

    if (
        not args.force
        and (RUNTIME_DIR / PYTHON_EXE).is_file()
        and MANIFEST.is_file()
    ):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        same_pins = (
            manifest.get("python_version") == PYTHON_VERSION
            and manifest.get("python_zip_sha256") == PYTHON_ZIP_SHA256
            and manifest.get("requirements_sha256") == sha256_file(REQUIREMENTS)
        )
        if same_pins:
            print(f"[runtime] 已是最新：{RUNTIME_DIR}")
            return 0
        print("[runtime] 版本或依赖清单已变，重建")

    cache_dir = Path(os.environ.get("TEMP", str(ROOT / "本地资料" / "out"))) / "mnx-runtime-cache"
    zip_path = cache_dir / f"python-{PYTHON_VERSION}-embed-amd64.zip"
    download_python_zip(zip_path)
    extract_runtime(zip_path)
    install_packages()
    versions = verify_runtime()
    write_manifest(versions)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
