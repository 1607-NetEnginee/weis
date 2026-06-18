"""
WEIS CLI - Command Line Interface
====================================
Entry point utama untuk semua command WEIS.
Dibangun dengan Typer + Rich untuk UX terminal modern.

Usage:
    weis client inspect <IP/MAC/hostname>
    weis airtime scan
    weis roaming analyze
    weis interference scan
    weis qos test <IP>
    weis dashboard
    weis client history <MAC>
    weis config snapshot
    weis config diff <router>
    weis report export <MAC>
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box

from weis.core.inspector import ClientInspector
from weis.core.config_loader import ConfigLoader
from weis.storage.database import Database, ClientRepository, AlertRepository

app = typer.Typer(
    name="weis",
    help="[bold cyan]WEIS[/] - WiFi Experience Intelligence System",
    rich_markup_mode="rich",
    no_args_is_help=True,
)

client_app = typer.Typer(help="Client troubleshooting commands")
airtime_app = typer.Typer(help="Airtime analysis commands")
roaming_app = typer.Typer(help="Roaming analysis commands")
qos_app = typer.Typer(help="QoS and bufferbloat analysis")
interference_app = typer.Typer(help="Interference detection")
config_app = typer.Typer(help="Config backup and diff")
report_app = typer.Typer(help="Report generation")

app.add_typer(client_app, name="client")
app.add_typer(airtime_app, name="airtime")
app.add_typer(roaming_app, name="roaming")
app.add_typer(qos_app, name="qos")
app.add_typer(interference_app, name="interference")
app.add_typer(config_app, name="config")
app.add_typer(report_app, name="report")

console = Console()

# ── Banner ──────────────────────────────────────────────────────────────────

BANNER = """
[bold cyan]
 ██╗    ██╗███████╗██╗███████╗
 ██║    ██║██╔════╝██║██╔════╝
 ██║ █╗ ██║█████╗  ██║███████╗
 ██║███╗██║██╔══╝  ██║╚════██║
 ╚███╔███╔╝███████╗██║███████║
  ╚══╝╚══╝ ╚══════╝╚═╝╚══════╝
[/bold cyan]
[dim]WiFi Experience Intelligence System v1.0.0[/dim]
[dim]"Melayani troubleshooting jaringan secepat angin"[/dim]
"""


def _get_inspector() -> ClientInspector:
    """Build inspector dengan config."""
    cfg = ConfigLoader.load()
    db = Database(cfg.db_path)
    db.initialize()
    return ClientInspector(cfg, db)


def _run(coro) -> None:
    """Helper untuk run async di CLI."""
    asyncio.run(coro)


# ── MAIN CALLBACK ────────────────────────────────────────────────────────────

@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", "-v", help="Show version"),
    verbose: bool = typer.Option(False, "--verbose", help="Enable verbose logging"),
) -> None:
    """WEIS - WiFi Experience Intelligence System."""
    if verbose:
        logging.basicConfig(level=logging.DEBUG)
    else:
        logging.basicConfig(level=logging.WARNING)

    if version:
        console.print("[bold cyan]WEIS[/] v1.0.0")
        raise typer.Exit()

    if ctx.invoked_subcommand is None:
        console.print(BANNER)
        console.print("[yellow]Gunakan --help untuk daftar command.[/]")


# ── CLIENT COMMANDS ──────────────────────────────────────────────────────────

@client_app.command("inspect")
def client_inspect(
    target: str = typer.Argument(..., help="IP address, MAC address, hostname, atau username hotspot"),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
    export: Optional[str] = typer.Option(None, "--export", help="Export report ke file (json|html|pdf)"),
) -> None:
    """
    [bold]Inspeksi lengkap satu wireless client.[/]

    Contoh:
      weis client inspect 192.168.1.100
      weis client inspect AA:BB:CC:DD:EE:FF
      weis client inspect andi
    """
    console.print(f"\n[cyan]◉ Mencari client:[/] [bold]{target}[/]...\n")

    async def _run_inspect() -> None:
        inspector = _get_inspector()
        result = await inspector.inspect(target)

        if result is None:
            console.print(
                Panel(
                    f"[red]Client tidak ditemukan:[/] {target}\n\n"
                    "[dim]Pastikan client aktif dan terhubung ke jaringan.[/dim]",
                    title="[red]NOT FOUND[/]",
                    border_style="red"
                )
            )
            return

        _render_client_report(result, verbose=verbose)

        if export:
            from weis.reports.exporters import ReportExporter
            exporter = ReportExporter()
            path = await exporter.export(result, format=export)
            console.print(f"\n[green]✓ Report disimpan:[/] {path}")

    _run(_run_inspect())


@client_app.command("history")
def client_history(
    mac: str = typer.Argument(..., help="MAC address client"),
    limit: int = typer.Option(50, "--limit", "-n", help="Jumlah record"),
) -> None:
    """Tampilkan timeline history client (roaming, retry spike, disconnect)."""

    async def _run_history() -> None:
        inspector = _get_inspector()
        history = await inspector.get_history(mac, limit=limit)

        if not history:
            console.print(f"[yellow]Belum ada history untuk[/] {mac}")
            return

        table = Table(
            title=f"[cyan]Client History:[/] {mac}",
            box=box.MINIMAL_DOUBLE_HEAD,
            show_lines=True,
        )
        table.add_column("Waktu", style="dim", min_width=20)
        table.add_column("AP", style="cyan")
        table.add_column("RSSI", justify="right")
        table.add_column("Retry%", justify="right")
        table.add_column("Airtime%", justify="right")
        table.add_column("QoE", justify="right")
        table.add_column("Event")

        for row in history:
            qoe = row.get("qoe_score", 0)
            qoe_color = "green" if qoe >= 80 else "yellow" if qoe >= 60 else "red"
            table.add_row(
                str(row.get("captured_at", "")),
                str(row.get("ap_name", "")),
                str(row.get("rssi", "")),
                str(row.get("tx_retransmit", "")),
                str(row.get("tx_airtime", "")),
                f"[{qoe_color}]{qoe}[/{qoe_color}]",
                ""
            )

        console.print(table)

    _run(_run_history())


@client_app.command("list")
def client_list(
    building: Optional[str] = typer.Option(None, "--building", "-b"),
    show_problem: bool = typer.Option(False, "--problem", help="Tampilkan hanya client bermasalah"),
) -> None:
    """List semua client aktif di jaringan."""

    async def _run_list() -> None:
        inspector = _get_inspector()
        clients = await inspector.list_all_clients(building=building)

        if not clients:
            console.print("[yellow]Tidak ada client aktif ditemukan.[/]")
            return

        table = Table(
            title="[cyan]Active Wireless Clients[/]",
            box=box.SIMPLE_HEAD,
        )
        table.add_column("Hostname/MAC", style="bold")
        table.add_column("IP")
        table.add_column("AP")
        table.add_column("Building")
        table.add_column("RSSI", justify="right")
        table.add_column("Retry%", justify="right")
        table.add_column("Airtime%", justify="right")
        table.add_column("Band")
        table.add_column("QoE", justify="right")

        for client in clients:
            qoe = client.get("qoe_score", 100)
            qoe_color = "green" if qoe >= 80 else "yellow" if qoe >= 60 else "red"
            retry = client.get("tx_retransmit", 0)
            retry_color = "green" if retry < 10 else "yellow" if retry < 20 else "red"

            if show_problem and qoe >= 70:
                continue

            table.add_row(
                client.get("hostname") or client.get("mac_address", ""),
                client.get("ip_address", ""),
                client.get("ap_name", ""),
                client.get("building", ""),
                f"{client.get('rssi', '')} dBm",
                f"[{retry_color}]{retry}%[/{retry_color}]",
                f"{client.get('tx_airtime', '')}%",
                client.get("band", ""),
                f"[{qoe_color}]{qoe}[/{qoe_color}]",
            )

        console.print(table)
        console.print(f"\n[dim]Total: {len(clients)} clients[/dim]")

    _run(_run_list())


# ── AIRTIME COMMANDS ─────────────────────────────────────────────────────────

@airtime_app.command("scan")
def airtime_scan(
    building: Optional[str] = typer.Option(None, "--building", "-b"),
    threshold: int = typer.Option(75, "--threshold", help="Alert threshold %"),
) -> None:
    """Scan airtime usage semua AP. Deteksi congestion dan low-rate clients."""

    async def _run_airtime() -> None:
        from weis.analyzer.airtime.scanner import AirtimeScanner
        inspector = _get_inspector()
        scanner = AirtimeScanner(inspector.multi_client)
        results = await scanner.scan_all(building=building)

        table = Table(
            title="[cyan]Airtime Analysis[/]",
            box=box.MINIMAL_DOUBLE_HEAD
        )
        table.add_column("AP", style="bold cyan", min_width=20)
        table.add_column("Building")
        table.add_column("Clients", justify="right")
        table.add_column("TX Airtime%", justify="right")
        table.add_column("RX Airtime%", justify="right")
        table.add_column("Total%", justify="right")
        table.add_column("Status")

        for r in results:
            total = r.get("total_airtime", 0)
            if total >= 90:
                status = "[red bold]● SATURATED[/]"
                color = "red"
            elif total >= 75:
                status = "[yellow bold]● HIGH[/]"
                color = "yellow"
            elif total >= 50:
                status = "[blue]● MODERATE[/]"
                color = "blue"
            else:
                status = "[green]● HEALTHY[/]"
                color = "green"

            table.add_row(
                r.get("ap_name", ""),
                r.get("building", ""),
                str(r.get("client_count", 0)),
                f"[{color}]{r.get('avg_tx_airtime', 0)}%[/{color}]",
                f"{r.get('avg_rx_airtime', 0)}%",
                f"[{color}]{total}%[/{color}]",
                status,
            )

        console.print(table)

    _run(_run_airtime())


# ── ROAMING COMMANDS ─────────────────────────────────────────────────────────

@roaming_app.command("analyze")
def roaming_analyze(
    building: Optional[str] = typer.Option(None, "--building", "-b"),
) -> None:
    """Analisis roaming: deteksi sticky client dan roaming gagal."""

    async def _run_roaming() -> None:
        from weis.wireless.roaming.analyzer import RoamingAnalyzer
        inspector = _get_inspector()
        analyzer = RoamingAnalyzer(inspector.capsman)
        results = await analyzer.analyze_all()

        if not results["sticky_clients"]:
            console.print("[green]✓ Tidak ada sticky client terdeteksi.[/]")
        else:
            console.print(
                Panel(
                    f"[yellow]Terdeteksi {len(results['sticky_clients'])} sticky client[/]",
                    title="[yellow]ROAMING ANALYSIS[/]"
                )
            )
            for sc in results["sticky_clients"]:
                console.print(
                    f"  [bold]{sc['mac']}[/] - Current: {sc['current_ap']} "
                    f"([red]{sc['current_rssi']} dBm[/]) → "
                    f"Better: {sc['better_ap']} ([green]{sc['better_rssi']} dBm[/])"
                )

    _run(_run_roaming())


# ── QOS COMMANDS ─────────────────────────────────────────────────────────────

@qos_app.command("test")
def qos_test(
    target: str = typer.Argument(..., help="IP address untuk QoS test"),
    duration: int = typer.Option(10, "--duration", "-d", help="Test duration detik"),
) -> None:
    """Test latency, bufferbloat, dan queue delay."""

    async def _run_qos() -> None:
        from weis.diagnostics.latency import LatencyProber
        prober = LatencyProber()

        console.print(f"\n[cyan]◉ Running QoS test ke[/] {target}...\n")

        with console.status("[cyan]Mengukur latency baseline..."):
            baseline = await prober.measure_baseline(target, count=10)

        console.print(f"  Latency idle   : [green]{baseline['avg_ms']:.1f}ms[/] "
                      f"(min {baseline['min_ms']:.1f} / max {baseline['max_ms']:.1f})")
        console.print(f"  Jitter         : [yellow]{baseline['jitter_ms']:.1f}ms[/]")
        console.print(f"  Packet loss    : {baseline['loss_pct']:.1f}%")

        if baseline["avg_ms"] > 100:
            console.print("\n  [red]⚠ Latency tinggi — kemungkinan bufferbloat.[/]")
            console.print("  [dim]Rekomendasi: Audit queue policy di router.[/dim]")
        elif baseline["avg_ms"] > 50:
            console.print("\n  [yellow]⚠ Latency moderate.[/]")
        else:
            console.print("\n  [green]✓ Latency sehat.[/]")

    _run(_run_qos())


# ── INTERFERENCE COMMANDS ─────────────────────────────────────────────────────

@interference_app.command("scan")
def interference_scan(
    interface: Optional[str] = typer.Option(None, "--interface", "-i"),
) -> None:
    """Scan channel interference dan deteksi rogue AP."""
    console.print("[cyan]◉ Scanning interference...[/]")
    console.print("[dim](Requires root dan wireless interface dalam monitor mode)[/dim]\n")

    async def _run_scan() -> None:
        from weis.wireless.scanner.channel_scanner import ChannelScanner
        scanner = ChannelScanner(interface=interface)
        results = await scanner.scan()

        if not results:
            console.print("[yellow]Tidak dapat scan. Pastikan interface tersedia.[/]")
            return

        for channel, data in sorted(results.items()):
            load = data.get("utilization", 0)
            color = "red" if load > 75 else "yellow" if load > 50 else "green"
            console.print(
                f"  CH {channel:>3}  [{color}]{load:3d}%[/{color}]  "
                f"APs: {data.get('ap_count', 0):2d}  "
                f"{'[red]CROWDED[/]' if load > 75 else ''}"
            )

    _run(_run_scan())


# ── CONFIG COMMANDS ───────────────────────────────────────────────────────────

@config_app.command("snapshot")
def config_snapshot(
    router: Optional[str] = typer.Option(None, "--router", help="Router host tertentu"),
) -> None:
    """Backup config semua router atau router tertentu."""

    async def _run_snapshot() -> None:
        from weis.snapshots.manager import SnapshotManager
        inspector = _get_inspector()
        mgr = SnapshotManager(inspector.multi_client, inspector.db)
        count = await mgr.backup_all(target_host=router)
        console.print(f"[green]✓ Backup selesai: {count} router disimpan.[/]")

    _run(_run_snapshot())


@config_app.command("diff")
def config_diff(
    router: str = typer.Argument(..., help="Router host"),
    section: str = typer.Option("capsman", "--section", "-s"),
) -> None:
    """Bandingkan config terkini dengan snapshot sebelumnya."""

    async def _run_diff() -> None:
        from weis.snapshots.manager import SnapshotManager
        inspector = _get_inspector()
        mgr = SnapshotManager(inspector.multi_client, inspector.db)
        diff = await mgr.compare_latest(router, section)

        if not diff:
            console.print("[green]✓ Tidak ada perubahan config.[/]")
        else:
            console.print(
                Panel(diff, title=f"[yellow]Config Diff:[/] {router}/{section}")
            )

    _run(_run_diff())


# ── DASHBOARD ─────────────────────────────────────────────────────────────────

@app.command("dashboard")
def dashboard() -> None:
    """Launch interactive TUI dashboard (realtime monitoring)."""
    console.print(BANNER)
    console.print("[cyan]Launching WEIS Dashboard...[/]\n")

    try:
        from weis.dashboards.tui.app import WeisApp
        WeisApp().run()
    except ImportError:
        console.print(
            "[red]Dashboard memerlukan Textual:[/] pip install textual"
        )


# ── REPORT COMMANDS ───────────────────────────────────────────────────────────

@report_app.command("export")
def report_export(
    target: str = typer.Argument(..., help="IP atau MAC address"),
    format: str = typer.Option("html", "--format", "-f", help="html|pdf|json"),
    output: Optional[str] = typer.Option(None, "--output", "-o"),
) -> None:
    """Export troubleshooting report untuk satu client."""

    async def _run_export() -> None:
        inspector = _get_inspector()
        result = await inspector.inspect(target)
        if not result:
            console.print(f"[red]Client tidak ditemukan:[/] {target}")
            return

        from weis.reports.exporters import ReportExporter
        exporter = ReportExporter()
        path = await exporter.export(result, format=format, output_path=output)
        console.print(f"[green]✓ Report:[/] {path}")

    _run(_run_export())


# ── RENDER HELPERS ────────────────────────────────────────────────────────────

def _render_client_report(result: dict, verbose: bool = False) -> None:
    """Render report ke terminal dengan format profesional."""
    client = result.get("client", {})
    rca = result.get("root_cause", {})
    issues = rca.get("issues", [])
    qoe = rca.get("qoe_score", 0)

    # Status color
    qoe_color = "green" if qoe >= 80 else "yellow" if qoe >= 60 else "red"

    # Header panel
    console.print(Panel(
        f"[bold white]{client.get('hostname') or client.get('mac_address')}[/]\n"
        f"[dim]{client.get('mac_address', '')}  •  {client.get('ip_address', '')}[/dim]",
        title="[cyan]◉ CLIENT INSPECTOR[/]",
        subtitle=f"[{qoe_color}]QoE Score: {qoe}/100[/{qoe_color}]",
        border_style="cyan",
    ))

    # Metrics table
    table = Table(box=box.SIMPLE, show_header=False, padding=(0, 2))
    table.add_column("Metric", style="dim", min_width=18)
    table.add_column("Value", style="bold")
    table.add_column("Status")

    def rssi_status(v):
        if v >= -60: return "[green]EXCELLENT[/]"
        if v >= -70: return "[blue]GOOD[/]"
        if v >= -80: return "[yellow]FAIR[/]"
        return "[red]POOR[/]"

    def retry_status(v):
        if v < 10: return "[green]GOOD[/]"
        if v < 20: return "[yellow]MODERATE[/]"
        if v < 35: return "[orange3]HIGH[/]"
        return "[red bold]CRITICAL[/]"

    def airtime_status(v):
        if v < 50: return "[green]HEALTHY[/]"
        if v < 75: return "[blue]MODERATE[/]"
        if v < 90: return "[yellow]HIGH[/]"
        return "[red bold]SATURATED[/]"

    rssi = client.get("rssi", 0)
    retry = client.get("tx_retransmit", 0)
    airtime = client.get("total_airtime", 0)

    table.add_row("Connected AP",  client.get("ap_name", "-"),  "")
    table.add_row("Building",      client.get("building", "-"),  "")
    table.add_row("Band / Channel", f"{client.get('band', '-')}  CH{client.get('channel', '-')}", "")
    table.add_row("RSSI",          f"{rssi} dBm",               rssi_status(rssi))
    table.add_row("SNR",           f"{client.get('snr', 0)} dB", "")
    table.add_row("TX Rate",       f"{client.get('tx_rate', 0)} Mbps", "")
    table.add_row("CCQ",           f"{client.get('tx_ccq', 0)}%", "")
    table.add_row("TX Retransmit", f"{retry}%",                  retry_status(retry))
    table.add_row("TX Airtime",    f"{airtime}%",                airtime_status(airtime))
    table.add_row("Uptime",        client.get("uptime", "-"),    "")

    console.print(table)

    # Root cause
    if issues:
        console.print("\n[bold white]ROOT CAUSE ANALYSIS:[/]")
        for issue in sorted(issues, key=lambda x: x.get("probability", 0), reverse=True)[:4]:
            sev = issue.get("severity", "")
            sev_color = {
                "CRITICAL": "red bold",
                "HIGH": "red",
                "MEDIUM": "yellow",
                "LOW": "blue",
            }.get(sev, "white")

            console.print(
                f"  [{sev_color}]{issue.get('probability'):3d}%[/{sev_color}]  "
                f"[bold]{issue.get('category', '')}[/]  "
                f"[{sev_color}][{sev}][/{sev_color}]"
            )
            if verbose:
                console.print(f"         [dim]{issue.get('description', '')}[/dim]")

    # Recommendations
    primary = rca.get("primary_cause", {})
    if primary and primary.get("recommendations"):
        console.print("\n[bold white]REKOMENDASI:[/]")
        for rec in primary.get("recommendations", [])[:4]:
            console.print(f"  [cyan]→[/] {rec}")

    console.print(f"\n[dim]{rca.get('one_liner', '')}[/dim]\n")


if __name__ == "__main__":
    app()
