"""
Storage Layer - SQLite Database
=================================
Schema dan async interface untuk persistence data WEIS.
Menyimpan: client history, events, snapshots, alerts, dan metrics.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncGenerator, Optional

logger = logging.getLogger("weis.storage")

# DDL - Database Schema
SCHEMA_SQL = """
-- Client registry dan history
CREATE TABLE IF NOT EXISTS clients (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    mac_address TEXT NOT NULL UNIQUE,
    hostname    TEXT,
    ip_address  TEXT,
    vendor      TEXT,
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Metric snapshots per client
CREATE TABLE IF NOT EXISTS client_metrics (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    mac_address     TEXT NOT NULL,
    ap_name         TEXT,
    router_host     TEXT,
    building        TEXT,
    rssi            INTEGER,
    snr             INTEGER,
    tx_rate         INTEGER,
    rx_rate         INTEGER,
    tx_retransmit   INTEGER,
    rx_retransmit   INTEGER,
    tx_airtime      INTEGER,
    rx_airtime      INTEGER,
    tx_ccq          INTEGER,
    channel         TEXT,
    band            TEXT,
    qoe_score       INTEGER,
    latency_ms      INTEGER,
    captured_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (mac_address) REFERENCES clients(mac_address)
);

-- Roaming events
CREATE TABLE IF NOT EXISTS roaming_events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    mac_address     TEXT NOT NULL,
    from_ap         TEXT,
    to_ap           TEXT,
    from_rssi       INTEGER,
    to_rssi         INTEGER,
    event_type      TEXT,   -- 'roam', 'disconnect', 'reconnect', 'sticky'
    event_time      DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Alert history
CREATE TABLE IF NOT EXISTS alerts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    mac_address     TEXT,
    ap_name         TEXT,
    building        TEXT,
    category        TEXT,
    severity        TEXT,
    probability     INTEGER,
    description     TEXT,
    recommendations TEXT,   -- JSON array
    resolved        BOOLEAN DEFAULT 0,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
    resolved_at     DATETIME
);

-- AP metric snapshots
CREATE TABLE IF NOT EXISTS ap_metrics (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ap_name         TEXT NOT NULL,
    router_host     TEXT,
    building        TEXT,
    channel         TEXT,
    client_count    INTEGER,
    avg_airtime     INTEGER,
    avg_rssi        INTEGER,
    avg_retransmit  INTEGER,
    captured_at     DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Config snapshots (backup)
CREATE TABLE IF NOT EXISTS config_snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    router_host     TEXT NOT NULL,
    building        TEXT,
    config_section  TEXT,   -- 'full', 'capsman', 'interface', etc.
    config_data     TEXT,   -- JSON
    hash            TEXT,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Troubleshooting reports
CREATE TABLE IF NOT EXISTS reports (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    mac_address     TEXT,
    report_type     TEXT,
    report_data     TEXT,   -- JSON full report
    qoe_score       INTEGER,
    primary_cause   TEXT,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Indexes untuk query cepat
CREATE INDEX IF NOT EXISTS idx_client_metrics_mac ON client_metrics(mac_address);
CREATE INDEX IF NOT EXISTS idx_client_metrics_time ON client_metrics(captured_at);
CREATE INDEX IF NOT EXISTS idx_roaming_events_mac ON roaming_events(mac_address);
CREATE INDEX IF NOT EXISTS idx_alerts_severity ON alerts(severity);
CREATE INDEX IF NOT EXISTS idx_alerts_resolved ON alerts(resolved);
CREATE INDEX IF NOT EXISTS idx_ap_metrics_name ON ap_metrics(ap_name);
"""


class Database:
    """
    Async SQLite database manager.
    Menggunakan executor untuk non-blocking I/O.
    """

    def __init__(self, db_path: str = "weis.db") -> None:
        self.db_path = Path(db_path)
        self._conn: Optional[sqlite3.Connection] = None

    def initialize(self) -> None:
        """Inisialisasi database dan buat schema."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        conn.close()
        logger.info(f"Database initialized: {self.db_path}")

    @asynccontextmanager
    async def connection(self) -> AsyncGenerator[sqlite3.Connection, None]:
        """Async context manager untuk database connection."""
        loop = asyncio.get_event_loop()
        conn = await loop.run_in_executor(
            None,
            lambda: sqlite3.connect(str(self.db_path))
        )
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            await loop.run_in_executor(None, conn.commit)
        except Exception:
            await loop.run_in_executor(None, conn.rollback)
            raise
        finally:
            await loop.run_in_executor(None, conn.close)

    async def execute(self, sql: str, params: tuple = ()) -> None:
        """Eksekusi query tanpa return value."""
        async with self.connection() as conn:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, lambda: conn.execute(sql, params))

    async def fetch_all(
        self, sql: str, params: tuple = ()
    ) -> list[dict[str, Any]]:
        """Fetch semua rows sebagai list of dict."""
        async with self.connection() as conn:
            loop = asyncio.get_event_loop()
            cursor = await loop.run_in_executor(
                None, lambda: conn.execute(sql, params)
            )
            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    async def fetch_one(
        self, sql: str, params: tuple = ()
    ) -> Optional[dict[str, Any]]:
        """Fetch satu row."""
        rows = await self.fetch_all(sql, params)
        return rows[0] if rows else None


class ClientRepository:
    """Repository untuk data client."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def upsert_client(
        self,
        mac: str,
        hostname: str = "",
        ip: str = "",
        vendor: str = ""
    ) -> None:
        """Insert atau update client."""
        await self.db.execute(
            """
            INSERT INTO clients (mac_address, hostname, ip_address, vendor)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(mac_address) DO UPDATE SET
                hostname   = excluded.hostname,
                ip_address = excluded.ip_address,
                updated_at = CURRENT_TIMESTAMP
            """,
            (mac, hostname, ip, vendor)
        )

    async def save_metrics(self, metrics: dict[str, Any]) -> None:
        """Simpan snapshot metrics client."""
        await self.db.execute(
            """
            INSERT INTO client_metrics
                (mac_address, ap_name, router_host, building, rssi, snr,
                 tx_rate, rx_rate, tx_retransmit, rx_retransmit,
                 tx_airtime, rx_airtime, tx_ccq, channel, band,
                 qoe_score, latency_ms)
            VALUES
                (:mac_address, :ap_name, :router_host, :building, :rssi, :snr,
                 :tx_rate, :rx_rate, :tx_retransmit, :rx_retransmit,
                 :tx_airtime, :rx_airtime, :tx_ccq, :channel, :band,
                 :qoe_score, :latency_ms)
            """,
            tuple(metrics.values())
        )

    async def get_client_history(
        self,
        mac: str,
        limit: int = 100
    ) -> list[dict[str, Any]]:
        """Ambil history metrics client."""
        return await self.db.fetch_all(
            """
            SELECT * FROM client_metrics
            WHERE mac_address = ?
            ORDER BY captured_at DESC
            LIMIT ?
            """,
            (mac, limit)
        )

    async def get_roaming_history(
        self,
        mac: str,
        limit: int = 50
    ) -> list[dict[str, Any]]:
        """Ambil history roaming events."""
        return await self.db.fetch_all(
            """
            SELECT * FROM roaming_events
            WHERE mac_address = ?
            ORDER BY event_time DESC
            LIMIT ?
            """,
            (mac, limit)
        )

    async def log_roaming_event(
        self,
        mac: str,
        from_ap: str,
        to_ap: str,
        from_rssi: int,
        to_rssi: int,
        event_type: str = "roam"
    ) -> None:
        """Catat event roaming."""
        await self.db.execute(
            """
            INSERT INTO roaming_events
                (mac_address, from_ap, to_ap, from_rssi, to_rssi, event_type)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (mac, from_ap, to_ap, from_rssi, to_rssi, event_type)
        )


class AlertRepository:
    """Repository untuk alert management."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def create_alert(
        self,
        mac: str,
        ap_name: str,
        building: str,
        category: str,
        severity: str,
        probability: int,
        description: str,
        recommendations: list[str]
    ) -> None:
        """Buat alert baru."""
        await self.db.execute(
            """
            INSERT INTO alerts
                (mac_address, ap_name, building, category, severity,
                 probability, description, recommendations)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (mac, ap_name, building, category, severity,
             probability, description, json.dumps(recommendations))
        )

    async def get_active_alerts(
        self,
        severity: Optional[str] = None
    ) -> list[dict[str, Any]]:
        """Ambil alert yang belum resolved."""
        if severity:
            return await self.db.fetch_all(
                "SELECT * FROM alerts WHERE resolved = 0 AND severity = ? ORDER BY created_at DESC",
                (severity,)
            )
        return await self.db.fetch_all(
            "SELECT * FROM alerts WHERE resolved = 0 ORDER BY created_at DESC"
        )

    async def resolve_alert(self, alert_id: int) -> None:
        """Mark alert sebagai resolved."""
        await self.db.execute(
            "UPDATE alerts SET resolved = 1, resolved_at = CURRENT_TIMESTAMP WHERE id = ?",
            (alert_id,)
        )
