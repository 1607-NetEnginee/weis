"""
CAPsMAN Integration Module
============================
Mengambil data wireless dari MikroTik CAPsMAN controller.
Fokus pada QoE metrics: signal, retry, airtime, PHY rate, roaming.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from weis.api.mikrotik.client import MikroTikClient, MultiRouterClient

logger = logging.getLogger("weis.wireless.capsman")


class SignalQuality(Enum):
    EXCELLENT = "EXCELLENT"   # >= -60 dBm
    GOOD = "GOOD"             # -60 to -70
    FAIR = "FAIR"             # -70 to -80
    POOR = "POOR"             # < -80


class AirtimeStatus(Enum):
    HEALTHY = "HEALTHY"       # < 50%
    MODERATE = "MODERATE"     # 50-75%
    HIGH = "HIGH"             # 75-90%
    SATURATED = "SATURATED"   # > 90%


class RetryStatus(Enum):
    GOOD = "GOOD"             # < 10%
    MODERATE = "MODERATE"     # 10-20%
    HIGH = "HIGH"             # 20-35%
    CRITICAL = "CRITICAL"     # > 35%


@dataclass
class WirelessClient:
    """Data lengkap satu wireless client dari CAPsMAN."""

    # Identity
    mac_address: str = ""
    ip_address: str = ""
    hostname: str = ""

    # AP Info
    ap_name: str = ""
    ap_mac: str = ""
    interface: str = ""
    building: str = ""
    router_host: str = ""

    # Signal Metrics
    rssi: int = 0           # dBm
    signal_strength: int = 0
    noise_floor: int = -95
    snr: int = 0            # dB

    # PHY Metrics
    tx_rate: int = 0        # Mbps
    rx_rate: int = 0        # Mbps
    tx_ccq: int = 0         # % client connection quality
    rx_ccq: int = 0

    # Retry Metrics (kunci QoE!)
    tx_retransmit: int = 0  # %
    rx_retransmit: int = 0

    # Airtime
    tx_airtime: int = 0     # %
    rx_airtime: int = 0
    total_airtime: int = 0

    # Channel
    channel: str = ""
    channel_width: str = ""
    band: str = ""          # 2.4GHz / 5GHz

    # Traffic
    tx_bytes: int = 0
    rx_bytes: int = 0
    tx_packets: int = 0
    rx_packets: int = 0

    # Session
    uptime: str = ""
    connected_at: Optional[datetime] = None
    last_seen: Optional[datetime] = None

    # QoE Computed
    signal_quality: SignalQuality = SignalQuality.POOR
    airtime_status: AirtimeStatus = AirtimeStatus.HEALTHY
    retry_status: RetryStatus = RetryStatus.GOOD

    def compute_qoe_metrics(self) -> None:
        """Hitung signal quality, airtime status, dan retry status."""
        # Signal Quality
        if self.rssi >= -60:
            self.signal_quality = SignalQuality.EXCELLENT
        elif self.rssi >= -70:
            self.signal_quality = SignalQuality.GOOD
        elif self.rssi >= -80:
            self.signal_quality = SignalQuality.FAIR
        else:
            self.signal_quality = SignalQuality.POOR

        # SNR
        if self.noise_floor and self.rssi:
            self.snr = self.rssi - self.noise_floor

        # Airtime
        self.total_airtime = self.tx_airtime + self.rx_airtime
        if self.total_airtime < 50:
            self.airtime_status = AirtimeStatus.HEALTHY
        elif self.total_airtime < 75:
            self.airtime_status = AirtimeStatus.MODERATE
        elif self.total_airtime < 90:
            self.airtime_status = AirtimeStatus.HIGH
        else:
            self.airtime_status = AirtimeStatus.SATURATED

        # Retry
        if self.tx_retransmit < 10:
            self.retry_status = RetryStatus.GOOD
        elif self.tx_retransmit < 20:
            self.retry_status = RetryStatus.MODERATE
        elif self.tx_retransmit < 35:
            self.retry_status = RetryStatus.HIGH
        else:
            self.retry_status = RetryStatus.CRITICAL


@dataclass
class AccessPoint:
    """Data satu AP dari CAPsMAN."""
    name: str = ""
    mac: str = ""
    identity: str = ""
    board: str = ""
    version: str = ""
    ip_address: str = ""
    building: str = ""
    router_host: str = ""
    state: str = ""
    connected_clients: int = 0
    channel: str = ""
    tx_power: str = ""


class CAPsMANCollector:
    """
    Pengumpul data CAPsMAN dari semua router.
    Mengambil registration-table, provision, dan cap-stats.
    """

    # RouterOS API Paths
    PATH_REGISTRATION = "/caps-man/registration-table"
    PATH_CAPS = "/caps-man/remote-cap"
    PATH_ACCESS_LIST = "/caps-man/access-list"
    PATH_INTERFACE = "/caps-man/interface"

    def __init__(self, multi_client: MultiRouterClient) -> None:
        self.client = multi_client

    async def get_all_clients(self) -> list[WirelessClient]:
        """
        Ambil semua wireless client dari semua router CAPsMAN.
        Paralel ke semua router sekaligus.
        """
        raw_data = await self.client.query_all(self.PATH_REGISTRATION)
        clients: list[WirelessClient] = []

        for router_host, entries in raw_data.items():
            building = self._resolve_building(router_host)
            for entry in entries:
                client = self._parse_registration_entry(
                    entry, router_host, building
                )
                client.compute_qoe_metrics()
                clients.append(client)

        logger.info(f"Collected {len(clients)} wireless clients from {len(raw_data)} routers")
        return clients

    async def find_client_by_mac(self, mac: str) -> Optional[WirelessClient]:
        """Cari client berdasarkan MAC address."""
        mac_normalized = mac.upper().replace("-", ":").strip()
        clients = await self.get_all_clients()
        for client in clients:
            if client.mac_address.upper() == mac_normalized:
                return client
        return None

    async def find_client_by_ip(self, ip: str) -> Optional[WirelessClient]:
        """Cari client berdasarkan IP address."""
        clients = await self.get_all_clients()
        for client in clients:
            if client.ip_address == ip:
                return client
        return None

    async def find_client_by_hostname(self, hostname: str) -> Optional[WirelessClient]:
        """Cari client berdasarkan hostname (partial match)."""
        clients = await self.get_all_clients()
        hostname_lower = hostname.lower()
        for client in clients:
            if hostname_lower in client.hostname.lower():
                return client
        return None

    async def get_clients_on_ap(self, ap_name: str) -> list[WirelessClient]:
        """Ambil semua client di satu AP tertentu."""
        clients = await self.get_all_clients()
        return [c for c in clients if c.ap_name == ap_name]

    async def get_all_access_points(self) -> list[AccessPoint]:
        """Ambil semua data AP (CAP) dari semua router."""
        raw_data = await self.client.query_all(self.PATH_CAPS)
        aps: list[AccessPoint] = []

        for router_host, entries in raw_data.items():
            building = self._resolve_building(router_host)
            for entry in entries:
                ap = AccessPoint(
                    name=entry.get("name", ""),
                    mac=entry.get("mac-address", ""),
                    identity=entry.get("identity", ""),
                    board=entry.get("board", ""),
                    version=entry.get("version", ""),
                    ip_address=entry.get("l2mtu", ""),
                    building=building,
                    router_host=router_host,
                    state=entry.get("state", ""),
                )
                aps.append(ap)

        return aps

    async def get_ap_client_count(self) -> dict[str, int]:
        """Hitung jumlah client per AP."""
        clients = await self.get_all_clients()
        counts: dict[str, int] = {}
        for client in clients:
            ap = client.ap_name
            counts[ap] = counts.get(ap, 0) + 1
        return counts

    def _parse_registration_entry(
        self,
        entry: dict[str, Any],
        router_host: str,
        building: str
    ) -> WirelessClient:
        """Parse raw RouterOS entry menjadi WirelessClient."""
        def safe_int(val: Any, default: int = 0) -> int:
            try:
                return int(str(val).replace("%", "").strip())
            except (ValueError, TypeError):
                return default

        def parse_rate(rate_str: str) -> int:
            """Parse rate string '433Mbps' -> 433"""
            try:
                return int(str(rate_str).replace("Mbps", "").split(".")[0])
            except (ValueError, TypeError):
                return 0

        client = WirelessClient(
            mac_address=entry.get("mac-address", ""),
            ip_address=entry.get("last-ip", ""),
            hostname=entry.get("comment", entry.get("mac-address", "")),
            ap_name=entry.get("interface", ""),
            interface=entry.get("interface", ""),
            building=building,
            router_host=router_host,
            rssi=safe_int(entry.get("signal-strength", 0)),
            signal_strength=safe_int(entry.get("signal-strength", 0)),
            noise_floor=safe_int(entry.get("signal-to-noise", -95)),
            tx_rate=parse_rate(entry.get("tx-rate", "0")),
            rx_rate=parse_rate(entry.get("rx-rate", "0")),
            tx_ccq=safe_int(entry.get("tx-ccq", 0)),
            rx_ccq=safe_int(entry.get("rx-ccq", 0)),
            tx_retransmit=safe_int(entry.get("tx-retransmit", 0)),
            rx_retransmit=safe_int(entry.get("rx-retransmit", 0)),
            tx_airtime=safe_int(entry.get("tx-airtime", 0)),
            rx_airtime=safe_int(entry.get("rx-airtime", 0)),
            channel=entry.get("channel", ""),
            band=entry.get("band", ""),
            tx_bytes=safe_int(entry.get("bytes", "0,0").split(",")[0] if "," in str(entry.get("bytes", "")) else 0),
            rx_bytes=safe_int(entry.get("bytes", "0,0").split(",")[1] if "," in str(entry.get("bytes", "")) else 0),
            uptime=entry.get("uptime", ""),
            last_seen=datetime.now(),
        )

        # Determine band from channel
        if client.channel:
            try:
                ch = int(client.channel.split("/")[0])
                client.band = "5GHz" if ch > 14 else "2.4GHz"
            except (ValueError, IndexError):
                pass

        return client

    def _resolve_building(self, router_host: str) -> str:
        """Resolve building name dari router host."""
        # Ini bisa dikonfigurasi dari file config
        # Default: gunakan host sebagai building name
        return router_host
