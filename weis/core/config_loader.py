"""
Configuration Loader
======================
Load config WEIS dari file YAML/TOML + .env
Credential disimpan terenkripsi menggunakan Fernet.
"""

from __future__ import annotations

import base64
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("weis.core.config")

DEFAULT_CONFIG_PATH = Path.home() / ".weis" / "config.yaml"
DEFAULT_KEY_PATH = Path.home() / ".weis" / ".key"


@dataclass
class WeisConfig:
    """Config lengkap WEIS."""

    # Routers
    routers: list[dict[str, Any]] = field(default_factory=list)

    # Database
    db_path: str = str(Path.home() / ".weis" / "weis.db")

    # Telegram
    telegram_token: str = ""
    telegram_chat_id: str = ""

    # Alert thresholds
    rssi_poor_threshold: int = -75
    retry_critical_threshold: int = 35
    airtime_saturated_threshold: int = 90
    ap_overload_threshold: int = 25

    # Performance
    concurrency: int = 12
    timeout: int = 15

    # VPN
    vpn_interface: Optional[str] = None

    # Logging
    log_level: str = "WARNING"
    log_file: Optional[str] = None


class ConfigLoader:
    """Load dan validasi config WEIS."""

    @classmethod
    def load(
        cls,
        config_path: Optional[str] = None
    ) -> WeisConfig:
        """
        Load config dari file dan environment variables.

        Priority: ENV VARS > config file > defaults
        """
        path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH

        config = WeisConfig()

        # Load dari file jika ada
        if path.exists():
            try:
                config = cls._load_from_file(path, config)
                logger.debug(f"Config loaded from: {path}")
            except Exception as e:
                logger.warning(f"Gagal load config dari {path}: {e}")

        # Override dari environment variables
        config = cls._load_from_env(config)

        # Validasi minimal
        if not config.routers:
            logger.warning("Tidak ada router dikonfigurasi. Gunakan config.yaml atau env vars.")

        return config

    @classmethod
    def _load_from_file(cls, path: Path, config: WeisConfig) -> WeisConfig:
        """Load config dari YAML file."""
        try:
            import yaml
        except ImportError:
            logger.warning("PyYAML tidak terinstall. Skip file config.")
            return config

        with open(path) as f:
            data = yaml.safe_load(f) or {}

        # Routers
        routers_data = data.get("routers", [])
        config.routers = cls._decrypt_router_credentials(routers_data)

        # Database
        if "database" in data:
            config.db_path = data["database"].get("path", config.db_path)

        # Telegram
        if "telegram" in data:
            config.telegram_token = data["telegram"].get("token", "")
            config.telegram_chat_id = data["telegram"].get("chat_id", "")

        # Thresholds
        if "thresholds" in data:
            t = data["thresholds"]
            config.rssi_poor_threshold = t.get("rssi_poor", config.rssi_poor_threshold)
            config.retry_critical_threshold = t.get("retry_critical", config.retry_critical_threshold)
            config.airtime_saturated_threshold = t.get("airtime_saturated", config.airtime_saturated_threshold)
            config.ap_overload_threshold = t.get("ap_overload", config.ap_overload_threshold)

        # Performance
        if "performance" in data:
            p = data["performance"]
            config.concurrency = p.get("concurrency", config.concurrency)
            config.timeout = p.get("timeout", config.timeout)

        # Logging
        if "logging" in data:
            l = data["logging"]
            config.log_level = l.get("level", config.log_level)
            config.log_file = l.get("file", config.log_file)

        return config

    @classmethod
    def _load_from_env(cls, config: WeisConfig) -> WeisConfig:
        """Override config dari environment variables."""
        # Telegram
        config.telegram_token = os.getenv("WEIS_TELEGRAM_TOKEN", config.telegram_token)
        config.telegram_chat_id = os.getenv("WEIS_TELEGRAM_CHAT_ID", config.telegram_chat_id)

        # DB
        config.db_path = os.getenv("WEIS_DB_PATH", config.db_path)

        # Single router override via env (untuk testing)
        router_host = os.getenv("WEIS_ROUTER_HOST")
        if router_host and not config.routers:
            config.routers = [{
                "host": router_host,
                "username": os.getenv("WEIS_ROUTER_USER", "admin"),
                "password": os.getenv("WEIS_ROUTER_PASS", ""),
                "name": "default",
                "building": "default",
            }]

        return config

    @classmethod
    def _decrypt_router_credentials(
        cls,
        routers: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Dekripsi password router jika terenkripsi.
        Format: 'ENC:base64encoded...'
        """
        key = cls._load_encryption_key()
        result = []

        for router in routers:
            r = router.copy()
            pwd = r.get("password", "")
            if isinstance(pwd, str) and pwd.startswith("ENC:"):
                if key:
                    try:
                        from cryptography.fernet import Fernet
                        f = Fernet(key)
                        r["password"] = f.decrypt(
                            base64.b64decode(pwd[4:])
                        ).decode()
                    except Exception as e:
                        logger.error(f"Gagal dekripsi password router {r.get('host')}: {e}")
                        r["password"] = ""
                else:
                    logger.warning("Encryption key tidak ditemukan. Password tidak bisa didekripsi.")
                    r["password"] = ""
            result.append(r)

        return result

    @classmethod
    def _load_encryption_key(cls) -> Optional[bytes]:
        """Load Fernet encryption key."""
        # Prioritas: env var > file
        key_env = os.getenv("WEIS_ENCRYPTION_KEY")
        if key_env:
            return key_env.encode()

        if DEFAULT_KEY_PATH.exists():
            return DEFAULT_KEY_PATH.read_bytes().strip()

        return None

    @classmethod
    def generate_key(cls) -> str:
        """Generate Fernet encryption key baru."""
        from cryptography.fernet import Fernet
        key = Fernet.generate_key()
        DEFAULT_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
        DEFAULT_KEY_PATH.write_bytes(key)
        DEFAULT_KEY_PATH.chmod(0o600)
        logger.info(f"Encryption key tersimpan: {DEFAULT_KEY_PATH}")
        return key.decode()

    @classmethod
    def encrypt_password(cls, password: str) -> str:
        """Enkripsi password untuk disimpan di config."""
        from cryptography.fernet import Fernet
        key = cls._load_encryption_key()
        if not key:
            key_str = cls.generate_key()
            key = key_str.encode()
        f = Fernet(key)
        encrypted = f.encrypt(password.encode())
        return f"ENC:{base64.b64encode(encrypted).decode()}"
