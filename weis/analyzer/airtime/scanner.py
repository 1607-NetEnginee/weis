"""
Airtime Scanner
=================
Menganalisa airtime usage per AP dari data CAPsMAN.
"""
from __future__ import annotations
import logging
from typing import Any, Optional
from weis.api.mikrotik.client import MultiRouterClient
from weis.wireless.capsman.collector import CAPsMANCollector

logger = logging.getLogger("weis.analyzer.airtime")


class AirtimeScanner:
    """Scan dan analisis airtime usage seluruh jaringan."""

    def __init__(self, multi_client: MultiRouterClient) -> None:
        self.multi_client = multi_client
        self.capsman = CAPsMANCollector(multi_client)

    async def scan_all(
        self,
        building: Optional[str] = None
    ) -> list[dict[str, Any]]:
        """
        Scan airtime semua AP.
        Returns list of AP dicts dengan airtime metrics.
        """
        clients = await self.capsman.get_all_clients()
        if building:
            clients = [c for c in clients if building.lower() in c.building.lower()]

        ap_stats: dict[str, dict] = {}
        for c in clients:
            ap = c.ap_name
            if ap not in ap_stats:
                ap_stats[ap] = {
                    "ap_name": ap,
                    "building": c.building,
                    "clients": 0,
                    "sum_tx_airtime": 0,
                    "sum_rx_airtime": 0,
                    "low_rate_clients": 0,
                }
            ap_stats[ap]["clients"] += 1
            ap_stats[ap]["sum_tx_airtime"] += c.tx_airtime
            ap_stats[ap]["sum_rx_airtime"] += c.rx_airtime
            if c.tx_rate <= 54:
                ap_stats[ap]["low_rate_clients"] += 1

        results = []
        for ap_data in ap_stats.values():
            n = ap_data["clients"]
            ap_data["avg_tx_airtime"] = ap_data["sum_tx_airtime"] // max(n, 1)
            ap_data["avg_rx_airtime"] = ap_data["sum_rx_airtime"] // max(n, 1)
            ap_data["total_airtime"] = ap_data["avg_tx_airtime"] + ap_data["avg_rx_airtime"]
            results.append(ap_data)

        results.sort(key=lambda x: x["total_airtime"], reverse=True)
        return results
