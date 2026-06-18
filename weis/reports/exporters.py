"""
Report Exporter
=================
Export troubleshooting report ke HTML, PDF, atau JSON.
Template HTML profesional dengan branding WEIS.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("weis.reports.exporters")

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WEIS Report — {hostname}</title>
<style>
  :root {{
    --bg: #0d1117;
    --surface: #161b22;
    --border: #21262d;
    --text: #c9d1d9;
    --muted: #8b949e;
    --cyan: #58d4e8;
    --green: #3fb950;
    --yellow: #d29922;
    --orange: #e3722a;
    --red: #f85149;
    --blue: #388bfd;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: var(--bg);
    color: var(--text);
    font-family: 'SF Mono', 'Cascadia Code', 'Fira Code', monospace;
    font-size: 13px;
    line-height: 1.6;
    padding: 2rem;
    max-width: 900px;
    margin: 0 auto;
  }}
  .header {{
    border-left: 4px solid var(--cyan);
    padding: 1rem 1.5rem;
    margin-bottom: 2rem;
    background: var(--surface);
    border-radius: 0 8px 8px 0;
  }}
  .header h1 {{ color: var(--cyan); font-size: 1.4rem; letter-spacing: 0.1em; }}
  .header .sub {{ color: var(--muted); margin-top: 0.3rem; }}
  .qoe-badge {{
    display: inline-block;
    padding: 0.4rem 1rem;
    border-radius: 999px;
    font-weight: bold;
    font-size: 1.1rem;
    margin-top: 0.5rem;
  }}
  .qoe-green {{ background: #0d3320; color: var(--green); border: 1px solid var(--green); }}
  .qoe-yellow {{ background: #2d2206; color: var(--yellow); border: 1px solid var(--yellow); }}
  .qoe-red {{ background: #2d0908; color: var(--red); border: 1px solid var(--red); }}
  .section {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1.5rem;
    margin-bottom: 1.5rem;
  }}
  .section h2 {{
    color: var(--cyan);
    font-size: 0.85rem;
    letter-spacing: 0.15em;
    text-transform: uppercase;
    margin-bottom: 1rem;
    padding-bottom: 0.5rem;
    border-bottom: 1px solid var(--border);
  }}
  .metrics-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: 1rem;
  }}
  .metric {{
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 0.8rem 1rem;
  }}
  .metric .label {{ color: var(--muted); font-size: 0.75rem; text-transform: uppercase; }}
  .metric .value {{ font-size: 1.3rem; font-weight: bold; margin-top: 0.2rem; }}
  .green {{ color: var(--green); }}
  .yellow {{ color: var(--yellow); }}
  .orange {{ color: var(--orange); }}
  .red {{ color: var(--red); }}
  .cyan {{ color: var(--cyan); }}
  .issue {{
    padding: 0.8rem 1rem;
    border-radius: 6px;
    margin-bottom: 0.8rem;
    border-left: 4px solid;
  }}
  .issue-critical {{ border-color: var(--red); background: #1a0808; }}
  .issue-high {{ border-color: var(--orange); background: #1a0d05; }}
  .issue-medium {{ border-color: var(--yellow); background: #1a1505; }}
  .issue-low {{ border-color: var(--blue); background: #050d1a; }}
  .issue .prob {{ float: right; font-weight: bold; font-size: 1.1rem; }}
  .issue .cat {{ font-weight: bold; font-size: 0.9rem; }}
  .issue .desc {{ color: var(--muted); margin-top: 0.3rem; font-size: 0.85rem; }}
  .recommendations {{ padding-left: 1.2rem; }}
  .recommendations li {{
    margin-bottom: 0.5rem;
    color: var(--text);
    padding: 0.3rem 0;
    border-bottom: 1px solid var(--border);
  }}
  .recommendations li:last-child {{ border-bottom: none; }}
  .footer {{
    text-align: center;
    color: var(--muted);
    font-size: 0.75rem;
    margin-top: 2rem;
    padding-top: 1rem;
    border-top: 1px solid var(--border);
  }}
</style>
</head>
<body>

<div class="header">
  <div class="sub">WEIS — WiFi Experience Intelligence System</div>
  <h1>◉ CLIENT INSPECTION REPORT</h1>
  <div class="sub">Generated: {generated_at}</div>
  <div class="qoe-badge qoe-{qoe_class}">QoE Score: {qoe_score}/100</div>
</div>

<div class="section">
  <h2>Client Identity</h2>
  <div class="metrics-grid">
    <div class="metric"><div class="label">Hostname</div><div class="value cyan">{hostname}</div></div>
    <div class="metric"><div class="label">MAC Address</div><div class="value">{mac_address}</div></div>
    <div class="metric"><div class="label">IP Address</div><div class="value">{ip_address}</div></div>
    <div class="metric"><div class="label">Connected AP</div><div class="value cyan">{ap_name}</div></div>
    <div class="metric"><div class="label">Building</div><div class="value">{building}</div></div>
    <div class="metric"><div class="label">Band / Channel</div><div class="value">{band} / CH{channel}</div></div>
    <div class="metric"><div class="label">Session Uptime</div><div class="value">{uptime}</div></div>
  </div>
</div>

<div class="section">
  <h2>Wireless Metrics</h2>
  <div class="metrics-grid">
    <div class="metric"><div class="label">RSSI</div><div class="value {rssi_class}">{rssi} dBm</div></div>
    <div class="metric"><div class="label">SNR</div><div class="value">{snr} dB</div></div>
    <div class="metric"><div class="label">TX Rate</div><div class="value">{tx_rate} Mbps</div></div>
    <div class="metric"><div class="label">RX Rate</div><div class="value">{rx_rate} Mbps</div></div>
    <div class="metric"><div class="label">TX CCQ</div><div class="value">{tx_ccq}%</div></div>
    <div class="metric"><div class="label">TX Retransmit</div><div class="value {retry_class}">{tx_retransmit}%</div></div>
    <div class="metric"><div class="label">TX Airtime</div><div class="value {airtime_class}">{tx_airtime}%</div></div>
    <div class="metric"><div class="label">RX Airtime</div><div class="value">{rx_airtime}%</div></div>
  </div>
</div>

<div class="section">
  <h2>Root Cause Analysis</h2>
  {issues_html}
</div>

<div class="section">
  <h2>Recommendations</h2>
  <ul class="recommendations">
  {recs_html}
  </ul>
</div>

<div class="section">
  <h2>Verdict</h2>
  <p>{one_liner}</p>
</div>

<div class="footer">
  WEIS v1.0.0 — WiFi Experience Intelligence System<br>
  "Melayani troubleshooting jaringan secepat angin"
</div>

</body>
</html>
"""


class ReportExporter:
    """Export troubleshooting report ke berbagai format."""

    def __init__(self, output_dir: str = ".") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    async def export(
        self,
        result: dict[str, Any],
        format: str = "html",
        output_path: Optional[str] = None
    ) -> str:
        """
        Export report ke file.

        Args:
            result: Dict dari ClientInspector.inspect()
            format: 'html', 'pdf', atau 'json'
            output_path: Path output opsional

        Returns:
            Path file yang dihasilkan
        """
        client = result.get("client", {})
        name = (client.get("hostname") or client.get("mac_address", "report")).replace(":", "")
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")

        if format == "json":
            path = output_path or str(self.output_dir / f"weis_{name}_{ts}.json")
            return self._export_json(result, path)
        elif format == "pdf":
            path = output_path or str(self.output_dir / f"weis_{name}_{ts}.pdf")
            return await self._export_pdf(result, path)
        else:  # html
            path = output_path or str(self.output_dir / f"weis_{name}_{ts}.html")
            return self._export_html(result, path)

    def _export_json(self, result: dict, path: str) -> str:
        """Export ke JSON."""
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False, default=str)
        logger.info(f"JSON report: {path}")
        return path

    def _export_html(self, result: dict, path: str) -> str:
        """Export ke HTML."""
        html = self._render_html(result)
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        logger.info(f"HTML report: {path}")
        return path

    async def _export_pdf(self, result: dict, path: str) -> str:
        """Export ke PDF via weasyprint."""
        html_content = self._render_html(result)
        try:
            import weasyprint
            import asyncio
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: weasyprint.HTML(string=html_content).write_pdf(path)
            )
        except ImportError:
            # Fallback: save sebagai HTML
            logger.warning("weasyprint tidak terinstall. Fallback ke HTML.")
            path = path.replace(".pdf", ".html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(html_content)
        return path

    def _render_html(self, result: dict) -> str:
        """Render HTML template."""
        client = result.get("client", {})
        rca = result.get("root_cause", {})
        issues = rca.get("issues", [])
        primary = rca.get("primary_cause", {})
        qoe = rca.get("qoe_score", 0)

        # QoE color class
        qoe_class = "green" if qoe >= 80 else "yellow" if qoe >= 60 else "red"

        # RSSI color
        rssi = client.get("rssi", 0)
        rssi_class = "green" if rssi >= -60 else "yellow" if rssi >= -75 else "red"

        # Retry color
        retry = client.get("tx_retransmit", 0)
        retry_class = "green" if retry < 10 else "yellow" if retry < 20 else "red"

        # Airtime color
        airtime = client.get("tx_airtime", 0)
        airtime_class = "green" if airtime < 50 else "yellow" if airtime < 75 else "red"

        # Issues HTML
        issues_html_parts = []
        sev_map = {
            "CRITICAL": "issue-critical",
            "HIGH": "issue-high",
            "MEDIUM": "issue-medium",
            "LOW": "issue-low",
        }
        for issue in sorted(issues, key=lambda x: x.get("probability", 0), reverse=True):
            sev = issue.get("severity", "LOW")
            css_class = sev_map.get(sev, "issue-low")
            issues_html_parts.append(f"""
    <div class="issue {css_class}">
      <span class="prob">{issue.get('probability', 0)}%</span>
      <div class="cat">{issue.get('category', '')} <small>[{sev}]</small></div>
      <div class="desc">{issue.get('description', '')}</div>
    </div>""")
        issues_html = "\n".join(issues_html_parts) if issues_html_parts else "<p>Tidak ada masalah terdeteksi.</p>"

        # Recommendations HTML
        recs = primary.get("recommendations", []) if primary else []
        recs_html = "\n".join(f"<li>{r}</li>" for r in recs) if recs else "<li>Monitor berkala.</li>"

        return HTML_TEMPLATE.format(
            hostname=client.get("hostname") or client.get("mac_address", "-"),
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            qoe_score=qoe,
            qoe_class=qoe_class,
            mac_address=client.get("mac_address", "-"),
            ip_address=client.get("ip_address", "-"),
            ap_name=client.get("ap_name", "-"),
            building=client.get("building", "-"),
            band=client.get("band", "-"),
            channel=client.get("channel", "-"),
            uptime=client.get("uptime", "-"),
            rssi=rssi,
            rssi_class=rssi_class,
            snr=client.get("snr", 0),
            tx_rate=client.get("tx_rate", 0),
            rx_rate=client.get("rx_rate", 0),
            tx_ccq=client.get("tx_ccq", 0),
            tx_retransmit=retry,
            retry_class=retry_class,
            tx_airtime=airtime,
            airtime_class=airtime_class,
            rx_airtime=client.get("rx_airtime", 0),
            issues_html=issues_html,
            recs_html=recs_html,
            one_liner=rca.get("one_liner", ""),
        )
