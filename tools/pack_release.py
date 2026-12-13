"""Package source and compiled assets with the synthetic demo only."""

import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DEMO = "data/annual_runs/demo_2027/annual_seed.json"
TREES = (
    "autoshift",
    "autoshift_web",
    "config",
    "docs",
    "frontend/src",
    "frontend/public",
    "frontend/dist",
    "tests",
    "tools",
)
FILES = (
    "README.md",
    "start_web.cmd",
    ".gitignore",
    "pyproject.toml",
    "settings.py",
    "setup_web.py",
    "frontend/index.html",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/tsconfig.json",
    "frontend/vite.config.ts",
    DEMO,
)
SUFFIXES = {
    ".py",
    ".sql",
    ".vue",
    ".ts",
    ".css",
    ".json",
    ".js",
    ".md",
    ".html",
    ".svg",
    ".png",
}


def sources():
    for item in FILES:
        yield ROOT / item
    yield from ROOT.glob("run_*.py")
    yield from ROOT.glob("requirements*.txt")
    for folder in TREES:
        for file in (ROOT / folder).rglob("*"):
            if file.is_file() and file.suffix in SUFFIXES:
                yield file


def main():
    demo = json.loads((ROOT / DEMO).read_text(encoding="utf-8"))
    if not any("synthetic" in str(w).lower() for w in demo["context"]["warnings"]):
        raise ValueError("Refusing to bundle an unmarked demo")
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise FileNotFoundError("Build the frontend before packaging.")
    dest = ROOT / "handoff/AutoShift-v8.zip"
    dest.parent.mkdir(exist_ok=True)
    with ZipFile(dest, "w", compression=ZIP_DEFLATED) as archive:
        for file in sorted(sources()):
            if not file.resolve().is_relative_to(ROOT):
                raise ValueError(file)
            archive.write(file, "AuotShift_v8/" + file.relative_to(ROOT).as_posix())
    with ZipFile(dest) as archive:
        if archive.testzip() is not None:
            raise OSError("Archive verification failed")
        print(dest, len(archive.namelist()), "files")
    digest = sha256(dest.read_bytes()).hexdigest()
    dest.with_suffix(".sha256").write_text(f"{digest}  {dest.name}\n", encoding="ascii")


if __name__ == "__main__":
    main()
