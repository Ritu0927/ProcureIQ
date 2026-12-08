"""Download official bulk exports into an atomically published snapshot."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import is_zipfile

SOURCES = json.loads(Path(__file__).with_name("sources.json").read_text())


def utc():
    return datetime.now(timezone.utc).isoformat()


def download(name, source, directory):
    path = directory / f"{name}.{source['format']}"
    digest = hashlib.sha256()
    started = utc()
    result = subprocess.run(
        ["curl", "--fail", "--silent", "--show-error", "--location",
         "--proto", "=https", "--retry", "2", "--max-time", "180",
         "--output", str(path), "--write-out", "%{json}", source["url"]],
        capture_output=True, text=True,
    )
    if result.returncode:
        raise RuntimeError(f"{name} download failed: {result.stderr.strip()}")
    transfer = json.loads(result.stdout)
    metadata = {"resolved_url": transfer["url_effective"],
                "content_type": transfer["content_type"],
                "http_status": transfer["response_code"]}
    size = path.stat().st_size
    if metadata["http_status"] != 200 or not size or size != transfer["size_download"]:
        raise ValueError(f"{name}: empty or incomplete export")
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    with path.open("rb") as handle:
        if source["format"] == "csv" and handle.read(1024).lstrip().startswith(b"<"):
            raise ValueError(f"{name}: expected CSV, received markup")
    if source["format"] == "xlsx" and not is_zipfile(path):
        raise ValueError(f"{name}: invalid workbook")
    return {**source, **metadata, "file": path.name, "started_utc": started,
            "retrieved_utc": utc(), "bytes": size, "sha256": digest.hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    if args.snapshot.exists():
        parser.error("snapshot directory already exists")
    args.snapshot.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.snapshot.parent) as temp:
        staging = Path(temp) / "snapshot"
        staging.mkdir()
        with ThreadPoolExecutor() as pool:
            jobs = {name: pool.submit(download, name, source, staging)
                    for name, source in SOURCES.items()}
            manifest = {name: job.result() for name, job in jobs.items()}
        (staging / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        staging.rename(args.snapshot)


if __name__ == "__main__":
    main()
