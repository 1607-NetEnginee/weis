"""
Client Inspector
==================
Orchestrator utama untuk workflow inspeksi client.
Mengkoordinasi: CAPsMAN collector → RCA Engine → Storage → Report.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict
from typing import Any, Optional

from weis.api.mikrotik.client import MultiRouterClient, RouterPool
from weis.wireless.capsman.collector import CAPsMANCollector, WirelessClient
from weis.analyzer.rootcause.engine import RootCauseEngine
from weis.diagnostics.latency import LatencyProber
from weis.storage.database import Database, ClientRepository
from weis.core.config_loader import WeisConfig

logger = logging.getLogger("weis.core.inspector")


class ClientInspector:
    """
    Orkestrator utama inspeksi client.

    Alur kerja:
    1. Terima target (IP / MAC / hostname)
    2. Query semua router CAPsMAN secara paralel
    3. Temukan client
    4. Ukur latency
    5. Jalankan RCA Engine
    6. Simpan ke database
    7. Return report dict
    """

    def __init__(self, config: WeisConfig, db: Database) -> None:
        self.config = config
        self.db = db

        # Build router pool dari config
        self.pool = RouterPool()
        for router_cfg in config.routers:
            from weis.api.mikrotik.client import RouterCredential
            self.pool.add_router(RouterCredential(
                host=router_cfg["host"],
                username=router_cfg["username"],
                password=router_cfg["password"],
                port=router_cfg.get("port", 8728),
                ssl=router_cfg.get("ssl", False),
                name=router_cfg.get("name", router_cfg["host"]),
                building=router_cfg.get("building", router_cfg["host"]),
            ))

        self.multi_client = MultiRouterClient(self.pool)
        self.capsman = CAPsMANCollector(self.multi_client)
        self.rca_engine = RootCauseEngine()
        self.latency_prober = LatencyProber()
        self.client_repo = ClientRepository(db)

    async def inspect(self, target: str) -> Optional[dict[str, Any]]:
        """
        Inspeksi lengkap untuk satu client.

        Args:
            target: IP, MAC address, hostname, atau username hotspot

        Returns:
            Dict report lengkap atau None jika client tidak ditemukan
        """
        logger.info(f"Memulai inspeksi: {target}")

        # Step 1: Cari client
        client = await self._find_client(target)
        if client is None:
            logger.warning(f"Client tidak ditemukan: {target}")
            return None

        logger.info(f"Client ditemukan: {client.mac_address} @ {client.ap_name}")

        # Step 2: Hitung jumlah client di AP yang sama
        clients_on_ap = await self._count_clients_on_ap(client.ap_name)

        # Step 3: Ukur latency (jika IP tersedia)
        latency_ms = None
        dns_latency_ms = None
        if client.ip_address:
            try:
                latency_result = await asyncio.wait_for(
                    self.latency_prober.measure_baseline(
                        client.ip_address, count=5
                    ),
                    timeout=15.0
                )
                latency_ms = int(latency_result.get("avg_ms", 0))
                logger.debug(f"Latency ke {client.ip_address}: {latency_ms}ms")
            except asyncio.TimeoutError:
                logger.warning(f"Latency test timeout untuk {client.ip_address}")
            except Exception as e:
                logger.debug(f"Latency test gagal: {e}")

        # Step 4: RCA Engine
        rca_report = self.rca_engine.analyze(
            client=client,
            clients_on_same_ap=clients_on_ap,
            latency_ms=latency_ms,
            dns_latency_ms=dns_latency_ms,
        )

        # Step 5: Simpan ke database
        await self._persist(client, rca_report)

        # Step 6: Build result dict
        return self._build_result(client, rca_report, clients_on_ap, latency_ms)

    async def list_all_clients(
        self,
        building: Optional[str] = None
    ) -> list[dict[str, Any]]:
        """List semua active clients, opsional filter per building."""
        clients = await self.capsman.get_all_clients()

        if building:
            clients = [c for c in clients if building.lower() in c.building.lower()]

        results = []
        for client in clients:
            d = self._client_to_dict(client)
            d["qoe_score"] = self.rca_engine.analyze(
                client, clients_on_same_ap=0
            ).qoe_score
            results.append(d)

        return results

    async def get_history(
        self,
        mac: str,
        limit: int = 100
    ) -> list[dict[str, Any]]:
        """Ambil history metrics client dari database."""
        return await self.client_repo.get_client_history(mac, limit=limit)

    async def _find_client(self, target: str) -> Optional[WirelessClient]:
        """Cari client dengan berbagai metode secara paralel."""
        # Heuristik: tebak tipe target
        target_clean = target.strip()

        # MAC address: pola XX:XX:XX:XX:XX:XX atau XX-XX-XX-XX-XX-XX
        is_mac = (
            len(target_clean.replace(":", "").replace("-", "")) == 12
            and any(c in target_clean for c in [":", "-"])
        )

        # IP address: pola X.X.X.X
        is_ip = all(
            part.isdigit() and 0 <= int(part) <= 255
            for part in target_clean.split(".")
        ) if target_clean.count(".") == 3 else False

        # Parallel search
        tasks = []
        if is_mac:
            tasks.append(self.capsman.find_client_by_mac(target_clean))
        elif is_ip:
            tasks.append(self.capsman.find_client_by_ip(target_clean))
        else:
            # Coba keduanya: hostname dan IP
            tasks.extend([
                self.capsman.find_client_by_hostname(target_clean),
                self.capsman.find_client_by_ip(target_clean),
            ])

        results = await asyncio.gather(*tasks, return_exceptions=True)

        for r in results:
            if isinstance(r, WirelessClient):
                return r

        # Fallback: cari di semua metode
        for method in [
            self.capsman.find_client_by_mac,
            self.capsman.find_client_by_ip,
            self.capsman.find_client_by_hostname,
        ]:
            try:
                result = await method(target_clean)
                if result:
                    return result
            except Exception:
                pass

        return None

    async def _count_clients_on_ap(self, ap_name: str) -> int:
        """Hitung jumlah client aktif di AP tertentu."""
        try:
            counts = await self.capsman.get_ap_client_count()
            return counts.get(ap_name, 0)
        except Exception:
            return 0

    async def _persist(
        self,
        client: WirelessClient,
        rca_report: Any
    ) -> None:
        """Simpan client dan metrics ke database."""
        try:
            await self.client_repo.upsert_client(
                mac=client.mac_address,
                hostname=client.hostname,
                ip=client.ip_address,
            )
            metrics = {
                "mac_address": client.mac_address,
                "ap_name": client.ap_name,
                "router_host": client.router_host,
                "building": client.building,
                "rssi": client.rssi,
                "snr": client.snr,
                "tx_rate": client.tx_rate,
                "rx_rate": client.rx_rate,
                "tx_retransmit": client.tx_retransmit,
                "rx_retransmit": client.rx_retransmit,
                "tx_airtime": client.tx_airtime,
                "rx_airtime": client.rx_airtime,
                "tx_ccq": client.tx_ccq,
                "channel": client.channel,
                "band": client.band,
                "qoe_score": rca_report.qoe_score,
                "latency_ms": rca_report.latency_estimate_ms,
            }
            await self.client_repo.save_metrics(metrics)
        except Exception as e:
            logger.error(f"Gagal simpan ke database: {e}")

    def _build_result(
        self,
        client: WirelessClient,
        rca_report: Any,
        clients_on_ap: int,
        latency_ms: Optional[int],
    ) -> dict[str, Any]:
        """Build dict result untuk CLI dan API."""
        issues_data = []
        for issue in rca_report.issues:
            issues_data.append({
                "category": issue.category.value,
                "severity": issue.severity.value,
                "probability": issue.probability,
                "description": issue.description,
                "evidence": issue.evidence,
                "recommendations": issue.recommendations,
            })

        primary = rca_report.primary_cause
        primary_data = None
        if primary:
            primary_data = {
                "category": primary.category.value,
                "severity": primary.severity.value,
                "probability": primary.probability,
                "description": primary.description,
                "recommendations": primary.recommendations,
            }

        return {
            "client": self._client_to_dict(client),
            "ap_context": {
                "clients_on_same_ap": clients_on_ap,
                "latency_ms": latency_ms,
            },
            "root_cause": {
                "qoe_score": rca_report.qoe_score,
                "verdict": rca_report.verdict,
                "one_liner": rca_report.one_liner,
                "primary_cause": primary_data,
                "issues": issues_data,
                "latency_estimate_ms": rca_report.latency_estimate_ms,
            },
        }

    def _client_to_dict(self, client: WirelessClient) -> dict[str, Any]:
        """Konversi WirelessClient ke dict."""
        return {
            "mac_address": client.mac_address,
            "ip_address": client.ip_address,
            "hostname": client.hostname,
            "ap_name": client.ap_name,
            "building": client.building,
            "router_host": client.router_host,
            "rssi": client.rssi,
            "snr": client.snr,
            "tx_rate": client.tx_rate,
            "rx_rate": client.rx_rate,
            "tx_retransmit": client.tx_retransmit,
            "rx_retransmit": client.rx_retransmit,
            "tx_airtime": client.tx_airtime,
            "rx_airtime": client.rx_airtime,
            "total_airtime": client.total_airtime,
            "tx_ccq": client.tx_ccq,
            "channel": client.channel,
            "band": client.band,
            "uptime": client.uptime,
            "signal_quality": client.signal_quality.value,
            "airtime_status": client.airtime_status.value,
            "retry_status": client.retry_status.value,
        }
