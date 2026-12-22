"""Download the Ghent 4G/LTE logs used by the `belgium_4g` scenario.

The logs are not redistributed in this repository. This script downloads
logs_all.zip (about 384 KB) from Ghent University, checks its SHA-256 and
extracts the 40 logs to data/belgium_4g/raw/. See data/belgium_4g/README.md for
the source and the citation the authors ask for.

    python3 scripts/fetch_belgium_4g.py            # download, verify, extract
    python3 scripts/fetch_belgium_4g.py --zip FILE # use an already downloaded zip
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

URL = "https://users.ugent.be/~jvdrhoof/dataset-4g/logs/logs_all.zip"
SHA256 = "1e5a6d0d2720341baaf5843a1e9962e5e5299746e71034255e2ecd2135d09732"
SIZE = 392_823
ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "data" / "belgium_4g"


def download(path: Path) -> None:
    print(f"Downloading {URL}")
    with urllib.request.urlopen(URL, timeout=60) as resp:
        data = resp.read(SIZE + 1)
    if len(data) != SIZE:
        sys.exit(f"Unexpected size {len(data)} bytes (expected {SIZE}); not saved.")
    path.write_bytes(data)


def verify(path: Path) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != SHA256:
        sys.exit(f"SHA-256 mismatch for {path}:\n  got      {digest}\n  expected {SHA256}")
    print("SHA-256 OK")


def extract(path: Path, out_dir: Path) -> int:
    """Extract only plain report_*.log files, flattening any folders."""
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name = PurePosixPath(info.filename).name
            if info.is_dir() or not (name.startswith("report_") and name.endswith(".log")):
                continue
            (out_dir / name).write_bytes(z.read(info))
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--zip", type=Path, help="use this zip instead of downloading")
    parser.add_argument("--out", type=Path, default=DEST / "raw", help="where to put the logs")
    args = parser.parse_args()

    zip_path = args.zip or DEST / "logs_all.zip"
    if args.zip is None and not zip_path.exists():
        DEST.mkdir(parents=True, exist_ok=True)
        download(zip_path)
    verify(zip_path)
    n = extract(zip_path, args.out)
    print(f"Extracted {n} logs to {args.out}")


if __name__ == "__main__":
    main()
