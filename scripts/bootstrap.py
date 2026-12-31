"""Install only the pinned verified Blood release inside this checkout."""
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.0.28"
ASSETS = {
    ("Darwin", "arm64"): ("macos-arm64", "67037f4b13d6e8eacfd9f320dac2a02f9f6fe393263bed06d02ba281db2d9ee1"),
}
TARGET = ROOT / ".toolchain" / f"v{VERSION}"

def sha(path):
    with open(path,"rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()

def check_version(path):
    env = dict(os.environ, BLOOD_TOOLCHAIN="local", BLOOD_TOOLCHAIN_AUTO="0", BLOOD_CALLS="off")
    p = subprocess.run([str(path / "blood"), "--version"], capture_output=True, text=True, check=True, env=env)
    if not p.stdout.startswith(f"blood {VERSION} "):
        raise RuntimeError("compiler version mismatch")
    print(p.stdout.strip())

def main():
    key = platform.system(), platform.machine()
    if key not in ASSETS or len(ASSETS[key][1]) != 64:
        raise SystemExit("Unsupported/unverified platform: consult the pinned upstream release")
    flavor, expected = ASSETS[key]
    if TARGET.is_dir():
        receipt = TARGET / ".archive-sha256"
        if not receipt.is_file() or receipt.read_text().strip() != expected:
            raise SystemExit("Existing toolchain lacks verified archive receipt; do not overwrite it")
        check_version(TARGET)
        return
    if shutil.disk_usage(ROOT).free < 2 * 1024**3:
        raise SystemExit("At least 2 GiB free space required")
    TARGET.parent.mkdir(exist_ok=True)
    filename=f"blood-{VERSION}-{flavor}.tar.gz"
    url=f"https://github.com/anomalyco/blood/releases/download/v{VERSION}/{filename}"
    with tempfile.TemporaryDirectory(prefix=".bootstrap-", dir=TARGET.parent) as temp:
        archive=Path(temp)/filename
        with urllib.request.urlopen(url,timeout=120) as response, archive.open("wb") as out:
            shutil.copyfileobj(response,out)
        if sha(archive)!=expected:raise RuntimeError("release SHA256 mismatch")
        staged=Path(temp)/"payload"
        staged.mkdir()
        with tarfile.open(archive) as tar:
            members=tar.getmembers()
            if not all(not m.name.startswith("/") and ".." not in Path(m.name).parts and (m.isfile() or m.isdir()) for m in members):
                raise RuntimeError("unsafe archive entry")
            if sum(m.size for m in members)>2_000_000_000:raise RuntimeError("archive exceeds size bound")
            tar.extractall(staged,filter="data")
        check_version(staged)
        (staged/".archive-sha256").write_text(expected+"\n")
        staged.rename(TARGET)
    print("Pinned toolchain installed locally")

if __name__=="__main__":main()
