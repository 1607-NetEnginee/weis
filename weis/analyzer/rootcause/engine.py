"""
Root Cause Analysis Engine
============================
Rule-based intelligent troubleshooting engine.
Bukan AI generatif. Murni logika deterministic berbasis pengalaman engineer senior.

WEIS berpikir seperti NOC engineer 10 tahun pengalaman.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from weis.wireless.capsman.collector import (
    WirelessClient, SignalQuality, AirtimeStatus, RetryStatus
)

logger = logging.getLogger("weis.analyzer.rootcause")


class IssueCategory(Enum):
    AIRTIME_CONGESTION = "AIRTIME_CONGESTION"
    HIGH_RETRANSMISSION = "HIGH_RETRANSMISSION"
    WEAK_SIGNAL = "WEAK_SIGNAL"
    STICKY_CLIENT = "STICKY_CLIENT"
    CHANNEL_INTERFERENCE = "CHANNEL_INTERFERENCE"
    LOW_PHY_RATE = "LOW_PHY_RATE"
    DNS_LATENCY = "DNS_LATENCY"
    BUFFERBLOAT = "BUFFERBLOAT"
    AP_OVERLOAD = "AP_OVERLOAD"
    ROAMING_FAILURE = "ROAMING_FAILURE"
    HIDDEN_NODE = "HIDDEN_NODE"
    BAND_STEERING_NEEDED = "BAND_STEERING_NEEDED"
    LEGACY_CLIENT = "LEGACY_CLIENT"
    OK = "OK"


class Severity(Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


@dataclass
class Issue:
    """Satu isu terdeteksi."""
    category: IssueCategory
    severity: Severity
    probability: int           # 0-100 %
    description: str
    evidence: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)


@dataclass
class RootCauseReport:
    """Hasil analisis root cause lengkap untuk satu client."""

    client: WirelessClient
    issues: list[Issue] = field(default_factory=list)
    primary_cause: Optional[Issue] = None
    latency_estimate_ms: int = 0
    qoe_score: int = 100       # 0-100

    # Summary
    verdict: str = ""
    one_liner: str = ""

    def compute_primary(self) -> None:
        """Tentukan root cause utama berdasarkan probabilitas tertinggi."""
        if not self.issues:
            self.primary_cause = Issue(
                category=IssueCategory.OK,
                severity=Severity.INFO,
                probability=100,
                description="Tidak ada masalah terdeteksi. Koneksi sehat.",
                recommendations=["Monitor berkala."]
            )
            self.verdict = "HEALTHY"
            self.qoe_score = 95
            return

        sorted_issues = sorted(self.issues, key=lambda i: i.probability, reverse=True)
        self.primary_cause = sorted_issues[0]
        self.verdict = sorted_issues[0].category.value

        # Hitung QoE score (dimulai 100, dikurangi per issue)
        score = 100
        penalty_map = {
            Severity.CRITICAL: 40,
            Severity.HIGH: 25,
            Severity.MEDIUM: 15,
            Severity.LOW: 5,
            Severity.INFO: 0,
        }
        for issue in sorted_issues[:3]:  # top 3 issues
            score -= penalty_map.get(issue.severity, 0)
        self.qoe_score = max(0, score)

    def to_summary_lines(self) -> list[str]:
        """Output ringkas untuk terminal."""
        lines = []
        lines.append(f"CLIENT        : {self.client.hostname or self.client.mac_address}")
        lines.append(f"AP            : {self.client.ap_name} ({self.client.building})")
        lines.append(f"RSSI          : {self.client.rssi} dBm  [{self.client.signal_quality.value}]")
        lines.append(f"SNR           : {self.client.snr} dB")
        lines.append(f"TX RATE       : {self.client.tx_rate} Mbps")
        lines.append(f"RETRANSMIT    : {self.client.tx_retransmit}%  [{self.client.retry_status.value}]")
        lines.append(f"AIRTIME       : {self.client.total_airtime}%  [{self.client.airtime_status.value}]")
        lines.append(f"CCQ           : {self.client.tx_ccq}%")
        lines.append(f"QoE SCORE     : {self.qoe_score}/100")
        lines.append("")
        lines.append("ROOT CAUSE ANALYSIS:")
        for issue in sorted(self.issues, key=lambda i: i.probability, reverse=True)[:3]:
            lines.append(f"  {issue.probability:3d}%  {issue.category.value}  [{issue.severity.value}]")
            lines.append(f"        {issue.description}")
        lines.append("")
        if self.primary_cause:
            lines.append("RECOMMENDATIONS:")
            for rec in (self.primary_cause.recommendations or []):
                lines.append(f"  → {rec}")
        return lines


class RootCauseEngine:
    """
    Mesin analisis root cause berbasis aturan.

    Setiap rule adalah satu metode analyze_* yang mengembalikan Issue opsional.
    Engine mengumpulkan semua issues lalu menghitung probabilitas gabungan.
    """

    # Thresholds (bisa dikonfigurasi)
    RSSI_POOR_THRESHOLD = -75
    RSSI_STICKY_THRESHOLD = -72
    RETRY_HIGH_THRESHOLD = 20
    RETRY_CRITICAL_THRESHOLD = 35
    AIRTIME_HIGH_THRESHOLD = 75
    AIRTIME_SATURATED_THRESHOLD = 90
    PHY_RATE_LOW_24GHZ = 54      # Mbps - legacy 802.11g
    PHY_RATE_LOW_5GHZ = 150
    CCQ_POOR_THRESHOLD = 60
    AP_CLIENT_OVERLOAD = 25      # > 25 clients/AP = crowded

    def analyze(
        self,
        client: WirelessClient,
        clients_on_same_ap: int = 0,
        latency_ms: Optional[int] = None,
        dns_latency_ms: Optional[int] = None,
    ) -> RootCauseReport:
        """
        Jalankan semua rule analysis terhadap satu client.

        Args:
            client: Data wireless client
            clients_on_same_ap: Jumlah client di AP yang sama
            latency_ms: Latency pengukuran (opsional)
            dns_latency_ms: DNS latency (opsional)

        Returns:
            RootCauseReport lengkap
        """
        report = RootCauseReport(client=client)
        issues: list[Issue] = []

        # Jalankan semua rule
        rules = [
            self._rule_airtime_congestion(client, clients_on_same_ap),
            self._rule_high_retransmission(client),
            self._rule_weak_signal(client),
            self._rule_sticky_client(client),
            self._rule_low_phy_rate(client),
            self._rule_ap_overload(client, clients_on_same_ap),
            self._rule_legacy_client(client),
            self._rule_band_steering(client),
        ]

        if latency_ms is not None:
            rules.append(self._rule_high_latency(client, latency_ms))

        if dns_latency_ms is not None:
            rules.append(self._rule_dns_latency(client, dns_latency_ms))

        for issue in rules:
            if issue is not None:
                issues.append(issue)

        # Normalize probabilities (cap 100)
        report.issues = issues
        report.compute_primary()

        # Latency estimate berdasarkan kondisi
        report.latency_estimate_ms = self._estimate_latency(client, latency_ms)

        # One-liner verdict
        if report.qoe_score >= 80:
            report.one_liner = "Koneksi sehat. Tidak ada masalah serius terdeteksi."
        elif report.qoe_score >= 60:
            report.one_liner = "Koneksi cukup baik namun ada degradasi performa."
        elif report.qoe_score >= 40:
            report.one_liner = "Koneksi bermasalah. Perlu tindakan segera."
        else:
            report.one_liner = "Koneksi sangat buruk. Intervensi kritis diperlukan."

        logger.info(
            f"RCA selesai untuk {client.mac_address}: "
            f"QoE={report.qoe_score}, issues={len(issues)}, "
            f"primary={report.primary_cause.category.value if report.primary_cause else 'OK'}"
        )
        return report

    # ------------------------------------------------------------------ #
    #                         RULE METHODS                                 #
    # ------------------------------------------------------------------ #

    def _rule_airtime_congestion(
        self, client: WirelessClient, clients_on_ap: int
    ) -> Optional[Issue]:
        """Deteksi airtime congestion — penyebab WiFi 'lemot' terbanyak."""
        prob = 0
        evidence = []
        recs = []

        if client.total_airtime >= self.AIRTIME_SATURATED_THRESHOLD:
            prob = 85
            evidence.append(f"Airtime total {client.total_airtime}% — saturated (>90%)")
            recs.append("Pindah client ke AP dengan airtime lebih rendah")
            recs.append("Aktifkan band steering ke 5GHz")
            recs.append("Audit client dengan rate rendah (legacy 802.11b/g)")
            recs.append("Pertimbangkan tambah AP atau load balancing")
        elif client.total_airtime >= self.AIRTIME_HIGH_THRESHOLD:
            prob = 60
            evidence.append(f"Airtime total {client.total_airtime}% — tinggi (>75%)")
            recs.append("Monitor tren airtime. Siapkan migrasi client jika naik.")
            recs.append("Cek apakah ada client legacy menurunkan MCS seluruh cell")

        if clients_on_ap >= self.AP_CLIENT_OVERLOAD and prob > 0:
            prob = min(prob + 15, 95)
            evidence.append(f"AP memiliki {clients_on_ap} client (>25 = crowded)")

        if prob == 0:
            return None

        return Issue(
            category=IssueCategory.AIRTIME_CONGESTION,
            severity=Severity.CRITICAL if prob >= 80 else Severity.HIGH,
            probability=prob,
            description="Airtime habis digunakan. WiFi = airtime sharing, bukan bandwidth sharing.",
            evidence=evidence,
            recommendations=recs,
        )

    def _rule_high_retransmission(self, client: WirelessClient) -> Optional[Issue]:
        """Deteksi retransmisi tinggi — indikator interference atau jarak."""
        prob = 0
        evidence = []
        recs = []

        if client.tx_retransmit >= self.RETRY_CRITICAL_THRESHOLD:
            prob = 80
            evidence.append(f"TX retransmit {client.tx_retransmit}% — kritis (>35%)")
            recs.append("Cek channel interference — jalankan weis interference scan")
            recs.append("Perkecil cell size atau tambah AP untuk coverage yang lebih baik")
            recs.append("Cek apakah ada hidden node problem")
            recs.append("Pertimbangkan ganti ke 5GHz (lebih sedikit interference)")
        elif client.tx_retransmit >= self.RETRY_HIGH_THRESHOLD:
            prob = 55
            evidence.append(f"TX retransmit {client.tx_retransmit}% — tinggi (>20%)")
            recs.append("Jalankan scan interference untuk identifikasi penyebab")

        # Korelasi dengan signal lemah
        if client.rssi < self.RSSI_POOR_THRESHOLD and prob > 0:
            prob = min(prob + 15, 90)
            evidence.append(f"Signal lemah ({client.rssi} dBm) memperkuat retransmit tinggi")

        if prob == 0:
            return None

        return Issue(
            category=IssueCategory.HIGH_RETRANSMISSION,
            severity=Severity.CRITICAL if prob >= 75 else Severity.HIGH,
            probability=prob,
            description="Retransmisi tinggi menyebabkan throughput turun dan latency melonjak.",
            evidence=evidence,
            recommendations=recs,
        )

    def _rule_weak_signal(self, client: WirelessClient) -> Optional[Issue]:
        """Deteksi sinyal lemah."""
        prob = 0
        evidence = []
        recs = []

        if client.rssi < -85:
            prob = 80
            evidence.append(f"RSSI sangat rendah: {client.rssi} dBm (< -85)")
            recs.append("Tambah AP atau repeater di area tersebut")
            recs.append("Cek posisi dan orientasi antena AP")
            recs.append("Audit obstruksi fisik (dinding beton, lift, ruang server)")
        elif client.rssi < self.RSSI_POOR_THRESHOLD:
            prob = 50
            evidence.append(f"RSSI lemah: {client.rssi} dBm (< -75)")
            recs.append("Cek apakah client bisa roam ke AP yang lebih dekat")
            recs.append("Audit dead zone coverage area")

        if prob == 0:
            return None

        return Issue(
            category=IssueCategory.WEAK_SIGNAL,
            severity=Severity.HIGH if prob >= 70 else Severity.MEDIUM,
            probability=prob,
            description="Signal lemah menyebabkan rate turun dan error meningkat.",
            evidence=evidence,
            recommendations=recs,
        )

    def _rule_sticky_client(self, client: WirelessClient) -> Optional[Issue]:
        """Deteksi sticky client — client tidak mau roam ke AP lebih baik."""
        # Heuristik: signal jelek tapi masih terhubung (tidak roam)
        prob = 0
        evidence = []
        recs = []

        if client.rssi < self.RSSI_STICKY_THRESHOLD:
            # Client masih terhubung dengan signal buruk
            prob = 65
            evidence.append(
                f"RSSI {client.rssi} dBm — client kemungkinan tidak mau roam"
            )
            recs.append("Aktifkan kick-on-weak-signal di CAPsMAN (threshold -75 dBm)")
            recs.append("Aktifkan 802.11r fast roaming di semua AP")
            recs.append("Pertimbangkan force-roam via kick client")
            recs.append("Cek apakah client support 802.11r/k/v")

        if prob == 0:
            return None

        return Issue(
            category=IssueCategory.STICKY_CLIENT,
            severity=Severity.MEDIUM,
            probability=prob,
            description="Sticky client: terhubung ke AP jauh padahal ada AP lebih dekat tersedia.",
            evidence=evidence,
            recommendations=recs,
        )

    def _rule_low_phy_rate(self, client: WirelessClient) -> Optional[Issue]:
        """Deteksi PHY rate rendah relatif terhadap band."""
        prob = 0
        evidence = []
        recs = []

        threshold = self.PHY_RATE_LOW_5GHZ if "5" in client.band else self.PHY_RATE_LOW_24GHZ

        if client.tx_rate > 0 and client.tx_rate <= threshold:
            prob = 50
            evidence.append(
                f"TX PHY rate sangat rendah: {client.tx_rate} Mbps di {client.band}"
            )
            recs.append("Cek interference channel — rate rendah = sinyal buruk atau crowded")
            recs.append("Cek apakah client support HT/VHT/HE (802.11n/ac/ax)")
            recs.append("Audit guard interval dan channel width")

        if client.tx_ccq < self.CCQ_POOR_THRESHOLD and prob > 0:
            prob = min(prob + 20, 75)
            evidence.append(f"CCQ rendah: {client.tx_ccq}% (< 60%) — quality buruk")

        if prob == 0:
            return None

        return Issue(
            category=IssueCategory.LOW_PHY_RATE,
            severity=Severity.MEDIUM,
            probability=prob,
            description="PHY rate rendah menyebabkan throughput terbatas meski koneksi ada.",
            evidence=evidence,
            recommendations=recs,
        )

    def _rule_ap_overload(
        self, client: WirelessClient, clients_on_ap: int
    ) -> Optional[Issue]:
        """Deteksi AP overload berdasarkan jumlah client."""
        if clients_on_ap < self.AP_CLIENT_OVERLOAD:
            return None

        prob = min(50 + (clients_on_ap - self.AP_CLIENT_OVERLOAD) * 2, 85)
        return Issue(
            category=IssueCategory.AP_OVERLOAD,
            severity=Severity.HIGH if prob >= 70 else Severity.MEDIUM,
            probability=prob,
            description=f"AP {client.ap_name} terlalu banyak client: {clients_on_ap}.",
            evidence=[f"{clients_on_ap} client aktif di AP ini"],
            recommendations=[
                "Aktifkan band steering untuk migrasi client ke band lain",
                "Pertimbangkan tambah AP untuk distribusi load",
                "Audit client yang tidak aktif (idle cleanup)",
            ],
        )

    def _rule_legacy_client(self, client: WirelessClient) -> Optional[Issue]:
        """Deteksi client legacy (802.11b/g) yang menurunkan seluruh cell."""
        if client.band == "2.4GHz" and client.tx_rate <= 54 and client.tx_rate > 0:
            return Issue(
                category=IssueCategory.LEGACY_CLIENT,
                severity=Severity.MEDIUM,
                probability=40,
                description="Client 2.4GHz dengan rate sangat rendah — kemungkinan device lama.",
                evidence=[f"TX rate {client.tx_rate} Mbps di 2.4GHz (802.11b/g mode)"],
                recommendations=[
                    "Nonaktifkan legacy rates di 2.4GHz (802.11b compatibility)",
                    "Set minimum basic rate ke 12Mbps atau lebih tinggi",
                    "Pertimbangkan isolasi atau upgrade device",
                ],
            )
        return None

    def _rule_band_steering(self, client: WirelessClient) -> Optional[Issue]:
        """Rekomendasikan band steering jika client ada di 2.4GHz dengan signal bagus."""
        if (client.band == "2.4GHz"
                and client.rssi >= -65
                and client.tx_rate >= 100):
            return Issue(
                category=IssueCategory.BAND_STEERING_NEEDED,
                severity=Severity.LOW,
                probability=35,
                description="Client 2.4GHz dengan signal bagus — candidate band steering ke 5GHz.",
                evidence=[
                    f"Band: {client.band}",
                    f"RSSI: {client.rssi} dBm (cukup untuk 5GHz)",
                ],
                recommendations=[
                    "Aktifkan band steering di CAPsMAN",
                    "Set 5GHz priority untuk client yang capable",
                    "Pastikan SSID 5GHz tersedia di area ini",
                ],
            )
        return None

    def _rule_high_latency(
        self, client: WirelessClient, latency_ms: int
    ) -> Optional[Issue]:
        """Deteksi latency tinggi."""
        if latency_ms > 100:
            return Issue(
                category=IssueCategory.BUFFERBLOAT,
                severity=Severity.HIGH if latency_ms > 200 else Severity.MEDIUM,
                probability=70,
                description=f"Latency tinggi: {latency_ms}ms — kemungkinan bufferbloat.",
                evidence=[f"Latency terukur: {latency_ms}ms"],
                recommendations=[
                    "Audit queue policy — pastikan menggunakan FQ-CoDel atau CAKE",
                    "Cek utilasi link upstream",
                    "Aktifkan queue shaping yang proper",
                ],
            )
        return None

    def _rule_dns_latency(
        self, client: WirelessClient, dns_latency_ms: int
    ) -> Optional[Issue]:
        """Deteksi DNS latency tinggi."""
        if dns_latency_ms > 50:
            return Issue(
                category=IssueCategory.DNS_LATENCY,
                severity=Severity.MEDIUM,
                probability=60,
                description=f"DNS latency {dns_latency_ms}ms — memperlambat browsing.",
                evidence=[f"DNS query time: {dns_latency_ms}ms"],
                recommendations=[
                    "Gunakan DNS resolver lokal (Unbound/Pi-hole)",
                    "Ganti DNS ke 1.1.1.1 atau 8.8.8.8",
                    "Cek DNS cache policy di router",
                ],
            )
        return None

    def _estimate_latency(
        self, client: WirelessClient, measured_ms: Optional[int]
    ) -> int:
        """Estimasi latency berdasarkan kondisi wireless."""
        if measured_ms:
            return measured_ms

        base = 5  # baseline ms
        if client.rssi < -80:
            base += 15
        if client.tx_retransmit > 20:
            base += client.tx_retransmit * 1
        if client.total_airtime > 80:
            base += 20
        return base
