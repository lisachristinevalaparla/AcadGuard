"""Backup and restore AcadGuard AI persistent storage (SQLite DB, ChromaDB, uploads, generated).

Usage:
    python scripts/backup.py backup
    python scripts/backup.py restore backups/acadguard_backup_YYYYMMDD_HHMMSS.zip
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sys
import zipfile

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DATA_DIR = (ROOT_DIR / "backend" / "data").resolve()
BACKUPS_DIR = (ROOT_DIR / "backups").resolve()

BACKUP_TARGETS = [
    "acadguard.db",
    "chroma_db",
    "user_uploads",
    "generated",
    "cohort_registry.json",
    "supersession_map.json",
]


def create_backup(output_dir: Path = BACKUPS_DIR) -> Path:
    """Create a timestamped zip archive of SQLite DB, ChromaDB, uploads, and generated files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    zip_path = output_dir / f"acadguard_backup_{ts}.zip"

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in BACKUP_TARGETS:
            src = BACKEND_DATA_DIR / rel
            if not src.exists():
                continue
            if src.is_file():
                zf.write(src, arcname=rel)
            else:
                for file_path in src.rglob("*"):
                    if file_path.is_file():
                        zf.write(file_path, arcname=file_path.relative_to(BACKEND_DATA_DIR).as_posix())

    return zip_path


def restore_backup(zip_path: Path, target_data_dir: Path = BACKEND_DATA_DIR) -> None:
    """Restore SQLite DB, ChromaDB, uploads, and generated files from a backup zip."""
    if not zip_path.exists():
        raise FileNotFoundError(f"Backup archive not found: {zip_path}")

    target_data_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.namelist():
            member_path = (target_data_dir / member).resolve()
            if not str(member_path).startswith(str(target_data_dir.resolve())):
                raise ValueError(f"Unsafe zip path detected: {member}")
        # Clean existing directory targets before extracting
        for rel in ("chroma_db", "user_uploads", "generated"):
            d = target_data_dir / rel
            if d.exists():
                shutil.rmtree(d)
        zf.extractall(target_data_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description="AcadGuard AI backup and restore tool.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("backup", help="Create timestamped backup zip in backups/")
    sub.add_parser("backup-raw", help="Backup raw_pdfs/ separately into backups/")
    res_p = sub.add_parser("restore", help="Restore from a backup zip")
    res_p.add_argument("zip_path", help="Path to backup zip file")

    args = parser.parse_args()
    if args.command == "backup":
        out = create_backup()
        print(f"Backup created: {out}")
        return 0
    if args.command == "backup-raw":
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        zip_path = BACKUPS_DIR / f"raw_pdfs_backup_{ts}.zip"
        raw_dir = BACKEND_DATA_DIR / "raw_pdfs"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fp in raw_dir.rglob("*"):
                if fp.is_file():
                    zf.write(fp, arcname=fp.relative_to(BACKEND_DATA_DIR).as_posix())
        print(f"Raw PDFs backup created: {zip_path}")
        return 0
    if args.command == "restore":
        restore_backup(Path(args.zip_path).resolve())
        print(f"Restored backup into: {BACKEND_DATA_DIR}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
