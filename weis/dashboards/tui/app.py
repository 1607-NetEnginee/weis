"""
WEIS TUI Dashboard
====================
Real-time network operations center menggunakan Textual.
Desain cyberpunk minimal — clean, cepat dibaca saat incident.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, ScrollableContainer
from textual.reactive import reactive
from textual.screen import Screen
from textual.timer import Timer
from textual.widgets import (
    DataTable, Footer, Header, Label, Log,
    ProgressBar, Rule, Sparkline, Static,
)
from rich.text import Text


# ── Helpers ──────────────────────────────────────────────────────────────────

def _qoe_color(score: int) -> str:
    if score >= 80: return "green"
    if score >= 60: return "yellow"
    return "red"

def _rssi_color(rssi: int) -> str:
    if rssi >= -60: return "bright_green"
    if rssi >= -70: return "green"
    if rssi >= -80: return "yellow"
    return "red"

def _retry_color(pct: int) -> str:
    if pct < 10: return "green"
    if pct < 20: return "yellow"
    if pct < 35: return "orange3"
    return "red"

def _airtime_color(pct: int) -> str:
    if pct < 50: return "green"
    if pct < 75: return "blue"
    if pct < 90: return "yellow"
    return "red"


# ── Building Status Widget ────────────────────────────────────────────────────

class BuildingStatusWidget(Static):
    """Panel status per gedung."""

    buildings: reactive[list[dict]] = reactive([])

    def render(self) -> Text:
        text = Text()
        text.append("  BUILDING STATUS\n", style="bold cyan")
        text.append("  " + "─" * 28 + "\n", style="dim")

        if not self.buildings:
            text.append("  Loading...\n", style="dim")
            return text

        for b in self.buildings:
            status = b.get("status", "UNKNOWN")
            name = b.get("name", "?")[:16]
            clients = b.get("clients", 0)

            if status == "HEALTHY":
                dot = "●"
                style = "green"
            elif status == "WARNING":
                dot = "●"
                style = "yellow"
            elif status == "CRITICAL":
                dot = "●"
                style = "red"
            else:
                dot = "○"
                style = "dim"

            text.append(f"  {dot} ", style=style)
            text.append(f"{name:<18}", style="bold white")
            text.append(f"{clients:3d}c\n", style="dim")

        return text


# ── AP Overview Widget ────────────────────────────────────────────────────────

class APOverviewWidget(Static):
    """Ringkasan AP dengan metric paling penting."""

    ap_data: reactive[list[dict]] = reactive([])

    def render(self) -> Text:
        text = Text()
        text.append("  ACCESS POINTS\n", style="bold cyan")
        text.append("  " + "─" * 50 + "\n", style="dim")
        text.append("  AP Name             Clients  Airtime  Retry   Status\n", style="dim")
        text.append("  " + "─" * 50 + "\n", style="dim")

        for ap in self.ap_data[:12]:  # max 12 rows
            name = ap.get("ap_name", "")[:20]
            clients = ap.get("clients", 0)
            airtime = ap.get("avg_airtime", 0)
            retry = ap.get("avg_retry", 0)

            # Status determination
            if airtime >= 90 or retry >= 35:
                status = "CRITICAL"
                status_style = "red bold"
            elif airtime >= 75 or retry >= 20:
                status = "WARNING"
                status_style = "yellow"
            else:
                status = "OK"
                status_style = "green"

            text.append(f"  {name:<22}", style="white")
            text.append(f"{clients:3d}      ", style="cyan")
            text.append(f"{airtime:3d}%     ", style=_airtime_color(airtime))
            text.append(f"{retry:3d}%    ", style=_retry_color(retry))
            text.append(f"{status}\n", style=status_style)

        return text


# ── Alert Feed Widget ─────────────────────────────────────────────────────────

class AlertFeedWidget(Log):
    """Live alert feed."""

    def add_alert(self, level: str, msg: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        styles = {
            "CRITICAL": "[bold red]",
            "HIGH": "[red]",
            "WARNING": "[yellow]",
            "INFO": "[dim]",
        }
        prefix = styles.get(level, "[white]")
        self.write_line(f"[dim]{timestamp}[/dim] {prefix}[{level}][/] {msg}")


# ── Top Clients Widget ────────────────────────────────────────────────────────

class TopClientsWidget(Static):
    """Top problematic clients."""

    clients: reactive[list[dict]] = reactive([])

    def render(self) -> Text:
        text = Text()
        text.append("  PROBLEMATIC CLIENTS\n", style="bold cyan")
        text.append("  " + "─" * 60 + "\n", style="dim")
        text.append(
            "  Client               AP                 RSSI   Retry  QoE\n",
            style="dim"
        )
        text.append("  " + "─" * 60 + "\n", style="dim")

        if not self.clients:
            text.append("  All clients healthy ✓\n", style="green")
            return text

        for c in self.clients[:8]:
            name = (c.get("hostname") or c.get("mac_address", ""))[:20]
            ap = c.get("ap_name", "")[:18]
            rssi = c.get("rssi", 0)
            retry = c.get("tx_retransmit", 0)
            qoe = c.get("qoe_score", 100)

            text.append(f"  {name:<22}", style="white")
            text.append(f"{ap:<20}", style="cyan")
            text.append(f"{rssi:4d}dBm ", style=_rssi_color(rssi))
            text.append(f"{retry:3d}%   ", style=_retry_color(retry))
            text.append(f"{qoe:3d}\n", style=_qoe_color(qoe))

        return text


# ── Stats Bar Widget ──────────────────────────────────────────────────────────

class StatsBarWidget(Static):
    """Status bar dengan angka kunci."""

    stats: reactive[dict] = reactive({})

    def render(self) -> Text:
        text = Text(no_wrap=True)
        s = self.stats

        text.append("  ", style="")
        text.append("CLIENTS ", style="dim")
        text.append(f"{s.get('total_clients', 0):4d}  ", style="bold cyan")

        text.append("APs ", style="dim")
        text.append(f"{s.get('total_aps', 0):3d}  ", style="bold white")

        text.append("CRITICAL ", style="dim")
        crit = s.get("critical_count", 0)
        text.append(f"{crit:3d}  ", style="bold red" if crit > 0 else "bold green")

        text.append("AVG QoE ", style="dim")
        qoe = s.get("avg_qoe", 100)
        text.append(f"{qoe:3d}  ", style=_qoe_color(qoe))

        text.append("AVG RETRY ", style="dim")
        retry = s.get("avg_retry", 0)
        text.append(f"{retry:3d}%  ", style=_retry_color(retry))

        updated = s.get("updated_at", "")
        text.append(f"  [dim]Updated: {updated}[/dim]")
        return text


# ── Main Dashboard Screen ─────────────────────────────────────────────────────

class DashboardScreen(Screen):
    """Main dashboard screen."""

    BINDINGS = [
        Binding("r", "refresh", "Refresh", show=True),
        Binding("c", "inspect_client", "Inspect", show=True),
        Binding("a", "airtime_view", "Airtime", show=True),
        Binding("q", "quit", "Quit", show=True),
        Binding("?", "help", "Help", show=False),
    ]

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)

        with Container(id="main-layout"):
            # Top stats bar
            yield StatsBarWidget(id="stats-bar")
            yield Rule()

            with Horizontal(id="middle-row"):
                # Left column: building status + alerts
                with Vertical(id="left-col"):
                    yield BuildingStatusWidget(id="building-status")
                    yield Rule()
                    yield AlertFeedWidget(id="alert-feed", max_lines=20)

                # Right column: AP overview + problematic clients
                with Vertical(id="right-col"):
                    yield APOverviewWidget(id="ap-overview")
                    yield Rule()
                    yield TopClientsWidget(id="top-clients")

        yield Footer()

    def on_mount(self) -> None:
        """Start refresh timer."""
        self._refresh_timer = self.set_interval(30, self._do_refresh)
        self._do_refresh_task = asyncio.create_task(self._initial_load())

    async def _initial_load(self) -> None:
        """Initial data load."""
        await self._do_refresh_async()

    def _do_refresh(self) -> None:
        """Trigger async refresh dari sync timer."""
        asyncio.create_task(self._do_refresh_async())

    async def _do_refresh_async(self) -> None:
        """Refresh semua data dari jaringan."""
        try:
            from weis.core.config_loader import ConfigLoader
            from weis.core.inspector import ClientInspector
            from weis.storage.database import Database

            cfg = ConfigLoader.load()
            db = Database(cfg.db_path)
            db.initialize()
            inspector = ClientInspector(cfg, db)

            clients = await inspector.list_all_clients()
            self._update_ui(clients)

        except Exception as e:
            alert_feed = self.query_one("#alert-feed", AlertFeedWidget)
            alert_feed.add_alert("WARNING", f"Refresh error: {e}")

    def _update_ui(self, clients: list[dict]) -> None:
        """Update semua widgets dengan data baru."""
        # Stats
        total = len(clients)
        critical = sum(1 for c in clients if c.get("qoe_score", 100) < 60)
        avg_qoe = sum(c.get("qoe_score", 100) for c in clients) // max(total, 1)
        avg_retry = sum(c.get("tx_retransmit", 0) for c in clients) // max(total, 1)

        stats_bar = self.query_one("#stats-bar", StatsBarWidget)
        stats_bar.stats = {
            "total_clients": total,
            "total_aps": len(set(c.get("ap_name", "") for c in clients)),
            "critical_count": critical,
            "avg_qoe": avg_qoe,
            "avg_retry": avg_retry,
            "updated_at": datetime.now().strftime("%H:%M:%S"),
        }

        # Buildings
        buildings_dict: dict[str, dict] = {}
        for c in clients:
            bld = c.get("building", "Unknown")
            if bld not in buildings_dict:
                buildings_dict[bld] = {"name": bld, "clients": 0, "min_qoe": 100}
            buildings_dict[bld]["clients"] += 1
            buildings_dict[bld]["min_qoe"] = min(
                buildings_dict[bld]["min_qoe"],
                c.get("qoe_score", 100)
            )

        for b in buildings_dict.values():
            min_qoe = b["min_qoe"]
            if min_qoe >= 80:
                b["status"] = "HEALTHY"
            elif min_qoe >= 60:
                b["status"] = "WARNING"
            else:
                b["status"] = "CRITICAL"

        building_widget = self.query_one("#building-status", BuildingStatusWidget)
        building_widget.buildings = list(buildings_dict.values())

        # AP Overview
        ap_dict: dict[str, dict] = {}
        for c in clients:
            ap = c.get("ap_name", "Unknown")
            if ap not in ap_dict:
                ap_dict[ap] = {
                    "ap_name": ap,
                    "building": c.get("building", ""),
                    "clients": 0,
                    "total_airtime": 0,
                    "total_retry": 0,
                }
            ap_dict[ap]["clients"] += 1
            ap_dict[ap]["total_airtime"] += c.get("tx_airtime", 0)
            ap_dict[ap]["total_retry"] += c.get("tx_retransmit", 0)

        ap_list = []
        for ap_data in ap_dict.values():
            n = ap_data["clients"]
            ap_data["avg_airtime"] = ap_data["total_airtime"] // max(n, 1)
            ap_data["avg_retry"] = ap_data["total_retry"] // max(n, 1)
            ap_list.append(ap_data)

        ap_list.sort(key=lambda x: x["avg_airtime"], reverse=True)
        ap_widget = self.query_one("#ap-overview", APOverviewWidget)
        ap_widget.ap_data = ap_list

        # Top problematic clients
        problematic = [c for c in clients if c.get("qoe_score", 100) < 70]
        problematic.sort(key=lambda x: x.get("qoe_score", 100))

        clients_widget = self.query_one("#top-clients", TopClientsWidget)
        clients_widget.clients = problematic[:8]

        # Alerts for new critical events
        alert_feed = self.query_one("#alert-feed", AlertFeedWidget)
        for c in problematic[:3]:
            if c.get("qoe_score", 100) < 40:
                alert_feed.add_alert(
                    "CRITICAL",
                    f"{c.get('hostname', c.get('mac_address', '?'))} @ "
                    f"{c.get('ap_name', '?')} — QoE {c.get('qoe_score')}  "
                    f"retry {c.get('tx_retransmit', 0)}%"
                )

    def action_refresh(self) -> None:
        asyncio.create_task(self._do_refresh_async())

    def action_quit(self) -> None:
        self.app.exit()


# ── App ───────────────────────────────────────────────────────────────────────

class WeisApp(App):
    """WEIS TUI Application."""

    CSS = """
    Screen {
        background: $surface;
    }

    #main-layout {
        height: 100%;
    }

    #stats-bar {
        height: 3;
        background: $boost;
        padding: 0 1;
    }

    #middle-row {
        height: 1fr;
    }

    #left-col {
        width: 35;
        border-right: tall $primary;
    }

    #right-col {
        width: 1fr;
    }

    #building-status {
        height: 18;
        background: $surface-darken-1;
    }

    #alert-feed {
        height: 1fr;
        border: tall $primary-darken-3;
    }

    #ap-overview {
        height: 18;
    }

    #top-clients {
        height: 1fr;
        background: $surface-darken-1;
    }

    Header {
        background: $primary-darken-2;
        color: $text;
    }

    Footer {
        background: $primary-darken-2;
    }

    Rule {
        color: $primary-darken-3;
    }
    """

    TITLE = "WEIS — WiFi Experience Intelligence System"
    SUB_TITLE = "Network Operations Center"

    def on_mount(self) -> None:
        self.push_screen(DashboardScreen())
