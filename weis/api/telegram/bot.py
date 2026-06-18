"""
Telegram Bot Integration
==========================
Bot Telegram untuk remote troubleshooting dari mana saja.
Engineer bisa inspect client langsung dari HP saat sedang WFH / luar kota.

Commands:
    /inspect <IP|MAC|hostname>  - Inspeksi client
    /status                     - Status semua gedung
    /airtime                    - Airtime summary
    /alerts                     - Active alerts
    /help                       - Bantuan
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

logger = logging.getLogger("weis.api.telegram")


class TelegramBot:
    """
    Telegram bot untuk WEIS.

    Menggunakan python-telegram-bot (async version).
    """

    def __init__(self, token: str, chat_id: str, inspector: Any) -> None:
        self.token = token
        self.chat_id = chat_id
        self.inspector = inspector

    async def start(self) -> None:
        """Start Telegram bot dengan long polling."""
        try:
            from telegram import Update
            from telegram.ext import (
                Application, CommandHandler, MessageHandler,
                filters, ContextTypes
            )
        except ImportError:
            logger.error(
                "python-telegram-bot tidak terinstall. "
                "Install: pip install python-telegram-bot"
            )
            return

        app = Application.builder().token(self.token).build()

        # Register handlers
        app.add_handler(CommandHandler("start", self._cmd_start))
        app.add_handler(CommandHandler("help", self._cmd_help))
        app.add_handler(CommandHandler("inspect", self._cmd_inspect))
        app.add_handler(CommandHandler("status", self._cmd_status))
        app.add_handler(CommandHandler("airtime", self._cmd_airtime))
        app.add_handler(CommandHandler("alerts", self._cmd_alerts))
        app.add_handler(CommandHandler("clients", self._cmd_clients))

        logger.info("Telegram bot started")
        await app.run_polling(drop_pending_updates=True)

    # ── Command Handlers ──────────────────────────────────────────────────────

    async def _cmd_start(self, update, context) -> None:
        await update.message.reply_text(
            "🌐 *WEIS — WiFi Experience Intelligence System*\n\n"
            "Saya siap membantu troubleshooting jaringan WiFi Anda.\n\n"
            "Ketik /help untuk daftar command.",
            parse_mode="Markdown"
        )

    async def _cmd_help(self, update, context) -> None:
        msg = (
            "📋 *WEIS Commands*\n\n"
            "`/inspect <target>` — Inspeksi client (IP/MAC/hostname)\n"
            "`/status` — Status semua gedung\n"
            "`/airtime` — Airtime usage summary\n"
            "`/alerts` — Active alerts\n"
            "`/clients` — Daftar client bermasalah\n\n"
            "*Contoh:*\n"
            "`/inspect 192.168.1.100`\n"
            "`/inspect andi`\n"
            "`/inspect AA:BB:CC:DD:EE:FF`"
        )
        await update.message.reply_text(msg, parse_mode="Markdown")

    async def _cmd_inspect(self, update, context) -> None:
        """Inspeksi client."""
        if not context.args:
            await update.message.reply_text(
                "⚠️ Gunakan: `/inspect <IP|MAC|hostname>`",
                parse_mode="Markdown"
            )
            return

        target = " ".join(context.args)
        msg = await update.message.reply_text(f"🔍 Mencari `{target}`...", parse_mode="Markdown")

        try:
            result = await self.inspector.inspect(target)

            if result is None:
                await msg.edit_text(
                    f"❌ Client `{target}` tidak ditemukan.\n\n"
                    "_Pastikan client aktif dan terhubung._",
                    parse_mode="Markdown"
                )
                return

            reply = self._format_inspect_result(result)
            await msg.edit_text(reply, parse_mode="Markdown")

        except Exception as e:
            await msg.edit_text(f"❌ Error: {e}")
            logger.error(f"Telegram inspect error: {e}")

    async def _cmd_status(self, update, context) -> None:
        """Status semua gedung."""
        msg = await update.message.reply_text("⏳ Mengambil status jaringan...")

        try:
            clients = await self.inspector.list_all_clients()
            reply = self._format_status(clients)
            await msg.edit_text(reply, parse_mode="Markdown")
        except Exception as e:
            await msg.edit_text(f"❌ Error: {e}")

    async def _cmd_airtime(self, update, context) -> None:
        """Airtime summary."""
        msg = await update.message.reply_text("⏳ Scanning airtime...")

        try:
            clients = await self.inspector.list_all_clients()
            reply = self._format_airtime(clients)
            await msg.edit_text(reply, parse_mode="Markdown")
        except Exception as e:
            await msg.edit_text(f"❌ Error: {e}")

    async def _cmd_alerts(self, update, context) -> None:
        """Active alerts."""
        from weis.storage.database import AlertRepository
        repo = AlertRepository(self.inspector.db)
        alerts = await repo.get_active_alerts()

        if not alerts:
            await update.message.reply_text("✅ Tidak ada active alerts.")
            return

        lines = ["🚨 *Active Alerts*\n"]
        for a in alerts[:10]:
            sev = a.get("severity", "")
            icon = {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡"}.get(sev, "⚪")
            lines.append(
                f"{icon} `{a.get('category', '')}` — {a.get('building', '')}\n"
                f"   {a.get('description', '')[:80]}\n"
            )

        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

    async def _cmd_clients(self, update, context) -> None:
        """List problematic clients."""
        clients = await self.inspector.list_all_clients()
        problematic = [c for c in clients if c.get("qoe_score", 100) < 70]
        problematic.sort(key=lambda x: x.get("qoe_score", 100))

        if not problematic:
            await update.message.reply_text("✅ Semua client sehat.")
            return

        lines = [f"⚠️ *{len(problematic)} Client Bermasalah*\n"]
        for c in problematic[:8]:
            name = c.get("hostname") or c.get("mac_address", "?")[:17]
            qoe = c.get("qoe_score", 100)
            retry = c.get("tx_retransmit", 0)
            ap = c.get("ap_name", "?")
            icon = "🔴" if qoe < 40 else "🟡"
            lines.append(
                f"{icon} `{name}` @ {ap}\n"
                f"   QoE: {qoe}/100  Retry: {retry}%\n"
            )

        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

    # ── Formatters ────────────────────────────────────────────────────────────

    def _format_inspect_result(self, result: dict) -> str:
        """Format hasil inspect untuk Telegram."""
        client = result.get("client", {})
        rca = result.get("root_cause", {})
        issues = rca.get("issues", [])

        qoe = rca.get("qoe_score", 0)
        qoe_icon = "🟢" if qoe >= 80 else "🟡" if qoe >= 60 else "🔴"

        lines = [
            f"📱 *{client.get('hostname') or client.get('mac_address', '?')}*",
            f"MAC: `{client.get('mac_address', '-')}`",
            f"IP:  `{client.get('ip_address', '-')}`",
            "",
            f"📡 *{client.get('ap_name', '-')}* ({client.get('building', '-')})",
            f"Band: {client.get('band', '-')}  CH: {client.get('channel', '-')}",
            "",
            "📊 *Metrics*",
            f"RSSI:       `{client.get('rssi', 0)} dBm`",
            f"SNR:        `{client.get('snr', 0)} dB`",
            f"TX Rate:    `{client.get('tx_rate', 0)} Mbps`",
            f"CCQ:        `{client.get('tx_ccq', 0)}%`",
            f"Retransmit: `{client.get('tx_retransmit', 0)}%`",
            f"Airtime:    `{client.get('total_airtime', 0)}%`",
            "",
            f"{qoe_icon} *QoE Score: {qoe}/100*",
            "",
        ]

        if issues:
            lines.append("🔎 *Root Cause Analysis*")
            for issue in sorted(issues, key=lambda x: x.get("probability", 0), reverse=True)[:3]:
                prob = issue.get("probability", 0)
                cat = issue.get("category", "")
                lines.append(f"  `{prob:3d}%` {cat}")
            lines.append("")

        primary = rca.get("primary_cause", {})
        if primary and primary.get("recommendations"):
            lines.append("✅ *Rekomendasi*")
            for rec in primary.get("recommendations", [])[:3]:
                lines.append(f"  • {rec}")

        lines.append(f"\n_{rca.get('one_liner', '')}_")
        return "\n".join(lines)

    def _format_status(self, clients: list[dict]) -> str:
        """Format status gedung untuk Telegram."""
        buildings: dict[str, dict] = {}
        for c in clients:
            bld = c.get("building", "Unknown")
            if bld not in buildings:
                buildings[bld] = {"clients": 0, "min_qoe": 100, "max_retry": 0}
            buildings[bld]["clients"] += 1
            buildings[bld]["min_qoe"] = min(
                buildings[bld]["min_qoe"], c.get("qoe_score", 100)
            )
            buildings[bld]["max_retry"] = max(
                buildings[bld]["max_retry"], c.get("tx_retransmit", 0)
            )

        lines = [f"🏢 *Network Status — {len(buildings)} Gedung*\n"]
        for name, data in sorted(buildings.items()):
            min_qoe = data["min_qoe"]
            if min_qoe >= 80:
                icon = "🟢"
                status = "HEALTHY"
            elif min_qoe >= 60:
                icon = "🟡"
                status = "WARNING"
            else:
                icon = "🔴"
                status = "CRITICAL"

            lines.append(
                f"{icon} `{name:<16}` {data['clients']:3d}c  {status}"
            )

        total = len(clients)
        problems = sum(1 for c in clients if c.get("qoe_score", 100) < 70)
        lines.append(f"\nTotal: {total} clients  ⚠️ {problems} bermasalah")
        return "\n".join(lines)

    def _format_airtime(self, clients: list[dict]) -> str:
        """Format airtime summary untuk Telegram."""
        ap_data: dict[str, dict] = {}
        for c in clients:
            ap = c.get("ap_name", "Unknown")
            if ap not in ap_data:
                ap_data[ap] = {"clients": 0, "total_airtime": 0}
            ap_data[ap]["clients"] += 1
            ap_data[ap]["total_airtime"] += c.get("tx_airtime", 0)

        lines = ["📡 *Airtime Usage per AP*\n"]
        sorted_aps = sorted(
            ap_data.items(),
            key=lambda x: x[1]["total_airtime"] / max(x[1]["clients"], 1),
            reverse=True
        )

        for ap, data in sorted_aps[:10]:
            n = data["clients"]
            avg = data["total_airtime"] // max(n, 1)
            icon = "🔴" if avg >= 90 else "🟡" if avg >= 75 else "🟢"
            bar = "█" * (avg // 10)
            lines.append(f"{icon} `{ap[:18]:<18}` {avg:3d}% {bar}")

        return "\n".join(lines)

    async def send_alert(self, level: str, message: str) -> None:
        """Kirim alert ke Telegram channel."""
        try:
            from telegram import Bot
            bot = Bot(token=self.token)
            icons = {"CRITICAL": "🚨", "HIGH": "🔴", "WARNING": "🟡", "INFO": "ℹ️"}
            icon = icons.get(level, "⚪")
            await bot.send_message(
                chat_id=self.chat_id,
                text=f"{icon} *WEIS ALERT*\n`[{level}]` {message}",
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"Gagal kirim Telegram alert: {e}")
