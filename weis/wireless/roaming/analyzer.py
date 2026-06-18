"""
Roaming Analyzer
==================
Deteksi sticky client, roaming delay, dan roaming failure.
"""
from __future__ import annotations
import logging
from typing import Any
from weis.wireless.capsman.collector import CAPsMANCollector

logger = logging.getLogger("weis.wireless.roaming")

STICKY_RSSI_THRESHOLD = -72   # dBm
BETTER_AP_GAP = 10            # dB — AP "lebih baik" jika RSSI beda >= 10 dB


class RoamingAnalyzer:
    """Analisis roaming behavior dari data CAPsMAN."""

    def __init__(self, capsman: CAPsMANCollector) -> None:
        self.capsman = capsman

    async def analyze_all(self) -> dict[str, Any]:
        """
        Analisis semua client untuk deteksi sticky roaming.

        Returns:
            Dict dengan sticky_clients, roaming_events, summary
        """
        clients = await self.capsman.get_all_clients()
        ap_client_map: dict[str, list] = {}

        for client in clients:
            ap = client.ap_name
            if ap not in ap_client_map:
                ap_client_map[ap] = []
            ap_client_map[ap].append(client)

        sticky_clients = []

        for client in clients:
            if client.rssi >= STICKY_RSSI_THRESHOLD:
                continue  # Signal OK, skip

            # Cari AP yang lebih baik di building yang sama
            better_ap = None
            best_improvement = 0

            for ap_name, ap_clients in ap_client_map.items():
                if ap_name == client.ap_name:
                    continue
                # Heuristik: estimasi RSSI di AP lain dari clients yang ada di sana
                ap_avg_rssi = sum(c.rssi for c in ap_clients) / max(len(ap_clients), 1)
                improvement = ap_avg_rssi - client.rssi
                if improvement >= BETTER_AP_GAP and improvement > best_improvement:
                    best_improvement = improvement
                    better_ap = (ap_name, int(ap_avg_rssi))

            if better_ap:
                sticky_clients.append({
                    "mac": client.mac_address,
                    "hostname": client.hostname,
                    "current_ap": client.ap_name,
                    "current_rssi": client.rssi,
                    "better_ap": better_ap[0],
                    "better_rssi": better_ap[1],
                    "building": client.building,
                    "improvement_db": int(best_improvement),
                })

        return {
            "sticky_clients": sticky_clients,
            "total_clients": len(clients),
            "sticky_count": len(sticky_clients),
        }
