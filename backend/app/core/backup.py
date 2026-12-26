"""
RIDERGUARD Safe SQLite Online Backup Utility (Phase 5)
Uses Python's built-in sqlite3 Connection.backup() API so backups are safe
even while WAL mode is active and the server is running. Never modifies or
deletes the source database.
"""
import os
import sqlite3
from datetime import datetime, timezone
from app.core.config import settings


def create_database_backup(
    source_path: str = settings.DATABASE_PATH,
    backup_dir: str = None,
) -> str:
    """Create a timestamped, integrity-verified backup copy of riderguard.db."""
    if not os.path.exists(source_path):
        raise FileNotFoundError(f"Source database not found: {source_path}")

    if backup_dir is None:
        backup_dir = os.path.join(os.path.dirname(source_path), "backups")
    os.makedirs(backup_dir, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dest_path = os.path.join(backup_dir, f"riderguard_backup_{ts}.db")

    src_conn = sqlite3.connect(source_path)
    dst_conn = sqlite3.connect(dest_path)
    try:
        src_conn.backup(dst_conn)
        check = dst_conn.execute("PRAGMA integrity_check;").fetchone()
        if not check or check[0] != "ok":
            raise RuntimeError(f"Backup integrity check failed: {check}")
    finally:
        dst_conn.close()
        src_conn.close()

    return dest_path


if __name__ == "__main__":
    out = create_database_backup()
    print(f"Verified SQLite backup created: {out} ({os.path.getsize(out):,} bytes)")
