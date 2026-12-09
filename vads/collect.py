import shutil
import subprocess
import tempfile
from pathlib import Path

from vads.config import DOC_DIRS, RAW, REPO_URL, VERSIONS


def run(*cmd, cwd=None):
    subprocess.run(cmd, cwd=cwd, check=True, stdout=subprocess.DEVNULL)


def fetch_version(version: str, tag: str) -> None:
    dest = RAW / version
    if dest.exists():
        print(f"[{version}] already downloaded, skipping")
        return
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "cpython"
        print(f"[{version}] cloning docs from {tag} ...")
        run("git", "-c", "advice.detachedHead=false", "clone", "--quiet", "--depth", "1", "--filter=blob:none",
            "--sparse", "--branch", tag, REPO_URL, str(repo))
        run("git", "sparse-checkout", "set", *DOC_DIRS, cwd=repo)
        for d in DOC_DIRS:
            if (repo / d).is_dir():
                shutil.copytree(repo / d, dest / Path(d).name)
    n = len(list(dest.rglob("*.rst")))
    print(f"[{version}] saved {n} .rst files to {dest}")


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    for version, tag in VERSIONS.items():
        fetch_version(version, tag)


if __name__ == "__main__":
    main()
