"""
Config Snapshot Manager
=========================
Backup config router secara otomatis dan bandingkan diff.
"""
from __future__ import annotations
import hashlib
import json
import logging
from datetime import datetime
from typing import Any, Optional
from weis.api.mikrotik.client import MultiRouterClient
from weis.storage.database import Database

logger = logging.getLogger("weis.snapshots")

CAPSMAN_PATHS = [
    "/caps-man/configuration",
    "/caps-man/channel",
    "/caps-man/datapath",
    "/caps-man/security",
    "/caps-man/access-list",
]


class SnapshotManager:
    """Manager untuk backup dan versioning config router."""

    def __init__(self, multi_client: MultiRouterClient, db: Database) -> None:
        self.multi_client = multi_client
        self.db = db

    async def backup_all(
        self, target_host: Optional[str] = None
    ) -> int:
        """Backup semua router. Return jumlah router di-backup."""
        count = 0
        for path in CAPSMAN_PATHS:
            section = path.strip("/").replace("/", "_")
            try:
                if target_host:
                    data = await self.multi_client.query_selective(
                        [target_host], path
                    )
                else:
                    data = await self.multi_client.query_all(path)

                for host, entries in data.items():
                    config_json = json.dumps(entries, default=str)
                    config_hash = hashlib.md5(config_json.encode()).hexdigest()
                    await self.db.execute(
                        """
                        INSERT INTO config_snapshots
                            (router_host, config_section, config_data, hash)
                        VALUES (?, ?, ?, ?)
                        """,
                        (host, section, config_json, config_hash)
                    )
                    count += 1
            except Exception as e:
                logger.error(f"Backup gagal untuk {path}: {e}")

        return count

    async def compare_latest(
        self, router_host: str, section: str = "capsman_configuration"
    ) -> str:
        """Bandingkan 2 snapshot terbaru. Return diff string."""
        rows = await self.db.fetch_all(
            """
            SELECT config_data, created_at FROM config_snapshots
            WHERE router_host = ? AND config_section LIKE ?
            ORDER BY created_at DESC LIMIT 2
            """,
            (router_host, f"%{section}%")
        )

        if len(rows) < 2:
            return ""

        import difflib
        old_lines = json.dumps(
            json.loads(rows[1]["config_data"]), indent=2
        ).splitlines(keepends=True)
        new_lines = json.dumps(
            json.loads(rows[0]["config_data"]), indent=2
        ).splitlines(keepends=True)

        diff = list(difflib.unified_diff(
            old_lines, new_lines,
            fromfile=f"{router_host} [{rows[1]['created_at']}]",
            tofile=f"{router_host} [{rows[0]['created_at']}]",
        ))

        return "".join(diff) if diff else ""
