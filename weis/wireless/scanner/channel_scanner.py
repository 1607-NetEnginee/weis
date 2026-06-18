"""Channel Scanner - deteksi interference dan rogue AP menggunakan iw/tshark."""
from __future__ import annotations
import asyncio, logging
from typing import Optional
logger = logging.getLogger("weis.wireless.scanner")

class ChannelScanner:
    """Scan channel menggunakan iw dan tshark (memerlukan root)."""
    def __init__(self, interface: Optional[str] = None):
        self.interface = interface or "wlan0"

    async def scan(self) -> dict[int, dict]:
        """Scan semua channel, return dict channel -> metrics."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "iw", "dev", self.interface, "scan",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
            return self._parse_scan(stdout.decode())
        except Exception as e:
            logger.warning(f"Channel scan gagal: {e}")
            return {}

    def _parse_scan(self, output: str) -> dict[int, dict]:
        """Parse output iw scan."""
        channels: dict[int, dict] = {}
        current_channel = None
        for line in output.splitlines():
            line = line.strip()
            if "DS Parameter set: channel" in line:
                try:
                    ch = int(line.split("channel")[-1].strip())
                    current_channel = ch
                    if ch not in channels:
                        channels[ch] = {"ap_count": 0, "utilization": 0}
                    channels[ch]["ap_count"] += 1
                except (ValueError, IndexError):
                    pass
        # Estimate utilization dari AP density
        for ch, data in channels.items():
            data["utilization"] = min(data["ap_count"] * 15, 100)
        return channels
