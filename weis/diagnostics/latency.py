"""
Latency Prober
================
Mengukur latency, jitter, dan packet loss ke target IP.
Digunakan untuk analisis bufferbloat dan QoS.
"""

from __future__ import annotations

import asyncio
import logging
import statistics
import time
from typing import Optional

logger = logging.getLogger("weis.diagnostics.latency")


class LatencyProber:
    """
    Pengukur latency menggunakan ICMP ping.
    Menghasilkan: avg, min, max, jitter, loss%.
    """

    async def measure_baseline(
        self,
        target: str,
        count: int = 10,
        interval: float = 0.2,
        timeout: float = 2.0,
    ) -> dict:
        """
        Ukur latency baseline ke target IP.

        Args:
            target: IP address target
            count: Jumlah ping
            interval: Interval antar ping (detik)
            timeout: Timeout per ping

        Returns:
            Dict dengan: avg_ms, min_ms, max_ms, jitter_ms, loss_pct
        """
        results: list[float] = []
        lost = 0

        for i in range(count):
            rtt = await self._ping_once(target, timeout)
            if rtt is not None:
                results.append(rtt)
            else:
                lost += 1
            if i < count - 1:
                await asyncio.sleep(interval)

        if not results:
            return {
                "avg_ms": 9999.0,
                "min_ms": 9999.0,
                "max_ms": 9999.0,
                "jitter_ms": 0.0,
                "loss_pct": 100.0,
                "samples": 0,
            }

        avg = statistics.mean(results)
        min_r = min(results)
        max_r = max(results)
        jitter = statistics.stdev(results) if len(results) > 1 else 0.0
        loss_pct = (lost / count) * 100

        return {
            "avg_ms": round(avg, 2),
            "min_ms": round(min_r, 2),
            "max_ms": round(max_r, 2),
            "jitter_ms": round(jitter, 2),
            "loss_pct": round(loss_pct, 1),
            "samples": len(results),
        }

    async def _ping_once(
        self,
        target: str,
        timeout: float = 2.0
    ) -> Optional[float]:
        """
        Ping sekali, return RTT dalam ms atau None jika timeout/error.
        Mencoba ping3 dulu, fallback ke subprocess ping.
        """
        # Method 1: ping3 (requires root atau cap_net_raw)
        try:
            import ping3
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None,
                lambda: ping3.ping(target, timeout=timeout, unit="ms")
            )
            if result is not None and result is not False:
                return float(result)
        except (ImportError, Exception):
            pass

        # Method 2: subprocess ping (fallback)
        try:
            start = time.monotonic()
            proc = await asyncio.create_subprocess_exec(
                "ping", "-c", "1", "-W", str(int(timeout)), target,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await asyncio.wait_for(
                proc.communicate(), timeout=timeout + 1
            )
            elapsed = (time.monotonic() - start) * 1000

            if proc.returncode == 0:
                # Parse "time=X.X ms" dari output
                output = stdout.decode()
                if "time=" in output:
                    try:
                        time_str = output.split("time=")[1].split()[0]
                        return float(time_str)
                    except (IndexError, ValueError):
                        return elapsed
            return None
        except (asyncio.TimeoutError, Exception):
            return None

    async def measure_dns_latency(
        self,
        hostname: str = "google.com",
        dns_server: str = "8.8.8.8"
    ) -> float:
        """Ukur DNS resolution latency dalam ms."""
        try:
            import socket
            loop = asyncio.get_event_loop()
            start = time.monotonic()
            await asyncio.wait_for(
                loop.run_in_executor(
                    None,
                    lambda: socket.getaddrinfo(hostname, None)
                ),
                timeout=5.0
            )
            elapsed_ms = (time.monotonic() - start) * 1000
            return round(elapsed_ms, 2)
        except Exception:
            return 9999.0
