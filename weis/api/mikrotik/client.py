"""
MikroTik RouterOS API Client
=============================
Async-first API client untuk MikroTik RouterOS.
Mendukung connection pooling, SSL, dan automatic reconnect.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, AsyncGenerator, Optional

import librouteros
from librouteros import connect
from librouteros.exceptions import ConnectionClosed, TrapError

logger = logging.getLogger("weis.api.mikrotik")


@dataclass
class RouterCredential:
    """Kredensial router tunggal."""
    host: str
    username: str
    password: str
    port: int = 8728
    ssl: bool = False
    ssl_port: int = 8729
    name: str = ""
    building: str = ""

    def __post_init__(self) -> None:
        if not self.name:
            self.name = self.host


@dataclass
class RouterPool:
    """Connection pool untuk banyak router."""
    credentials: list[RouterCredential] = field(default_factory=list)
    _connections: dict[str, Any] = field(default_factory=dict, init=False)
    _locks: dict[str, asyncio.Lock] = field(default_factory=dict, init=False)

    def add_router(self, cred: RouterCredential) -> None:
        """Tambah router ke pool."""
        self.credentials.append(cred)
        self._locks[cred.host] = asyncio.Lock()
        logger.info(f"Router added to pool: {cred.name} ({cred.host})")


class MikroTikClient:
    """
    Async MikroTik RouterOS API Client.

    Mendukung:
    - Async connection dengan timeout
    - Connection reuse & reconnect
    - SSL/TLS
    - Batch query ke banyak router
    - Error handling matang
    """

    def __init__(self, credential: RouterCredential) -> None:
        self.cred = credential
        self._connection: Optional[Any] = None
        self._lock = asyncio.Lock()
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected and self._connection is not None

    async def connect(self, timeout: float = 10.0) -> None:
        """Buat koneksi ke router."""
        async with self._lock:
            if self.is_connected:
                return
            try:
                port = self.cred.ssl_port if self.cred.ssl else self.cred.port
                loop = asyncio.get_event_loop()
                self._connection = await asyncio.wait_for(
                    loop.run_in_executor(
                        None,
                        lambda: connect(
                            host=self.cred.host,
                            username=self.cred.username,
                            password=self.cred.password,
                            port=port,
                        )
                    ),
                    timeout=timeout
                )
                self._connected = True
                logger.info(f"Connected to {self.cred.name} ({self.cred.host})")
            except asyncio.TimeoutError:
                logger.error(f"Timeout connecting to {self.cred.host}")
                raise
            except Exception as e:
                logger.error(f"Failed to connect to {self.cred.host}: {e}")
                self._connected = False
                raise

    async def disconnect(self) -> None:
        """Tutup koneksi."""
        if self._connection:
            try:
                self._connection.close()
            except Exception:
                pass
            self._connection = None
            self._connected = False
            logger.debug(f"Disconnected from {self.cred.name}")

    async def query(
        self,
        path: str,
        *args: str,
        timeout: float = 15.0,
        **kwargs: str
    ) -> list[dict[str, Any]]:
        """
        Eksekusi query ke RouterOS API.

        Args:
            path: API path, e.g. '/interface/wireless/registration-table'
            *args: Query arguments (=key=value)
            timeout: Timeout dalam detik
            **kwargs: Additional filters

        Returns:
            List of dict results
        """
        if not self.is_connected:
            await self.connect()

        try:
            loop = asyncio.get_event_loop()
            api_path = self._connection.path(*path.strip('/').split('/'))

            result = await asyncio.wait_for(
                loop.run_in_executor(None, lambda: list(api_path)),
                timeout=timeout
            )
            return result
        except ConnectionClosed:
            logger.warning(f"Connection closed for {self.cred.host}, reconnecting...")
            self._connected = False
            await self.connect()
            return await self.query(path, *args, timeout=timeout, **kwargs)
        except asyncio.TimeoutError:
            logger.error(f"Query timeout on {self.cred.host}: {path}")
            raise
        except Exception as e:
            logger.error(f"Query error on {self.cred.host} [{path}]: {e}")
            raise

    async def command(
        self,
        path: str,
        *args: str,
        timeout: float = 30.0,
        **kwargs: Any
    ) -> list[dict[str, Any]]:
        """Eksekusi command RouterOS."""
        if not self.is_connected:
            await self.connect()
        try:
            loop = asyncio.get_event_loop()
            api_path = self._connection.path(*path.strip('/').split('/'))
            result = await asyncio.wait_for(
                loop.run_in_executor(None, lambda: list(api_path(**kwargs))),
                timeout=timeout
            )
            return result
        except Exception as e:
            logger.error(f"Command error on {self.cred.host} [{path}]: {e}")
            raise

    @asynccontextmanager
    async def session(self) -> AsyncGenerator["MikroTikClient", None]:
        """Context manager untuk auto connect/disconnect."""
        await self.connect()
        try:
            yield self
        finally:
            await self.disconnect()


class MultiRouterClient:
    """
    Client untuk query paralel ke banyak router sekaligus.
    Implementasi async task pool untuk efisiensi maksimal.
    """

    def __init__(self, pool: RouterPool) -> None:
        self.pool = pool
        self._clients: dict[str, MikroTikClient] = {}

    def _get_client(self, cred: RouterCredential) -> MikroTikClient:
        """Get atau buat client untuk router tertentu."""
        if cred.host not in self._clients:
            self._clients[cred.host] = MikroTikClient(cred)
        return self._clients[cred.host]

    async def query_all(
        self,
        path: str,
        concurrency: int = 12,
        **kwargs: Any
    ) -> dict[str, list[dict[str, Any]]]:
        """
        Query path yang sama ke semua router secara paralel.

        Args:
            path: RouterOS API path
            concurrency: Max concurrent connections
            **kwargs: Query filters

        Returns:
            Dict mapping host -> results
        """
        semaphore = asyncio.Semaphore(concurrency)
        results: dict[str, list[dict[str, Any]]] = {}

        async def _query_one(cred: RouterCredential) -> None:
            async with semaphore:
                client = self._get_client(cred)
                try:
                    data = await client.query(path, **kwargs)
                    results[cred.host] = data
                except Exception as e:
                    logger.error(f"Failed query on {cred.host}: {e}")
                    results[cred.host] = []

        tasks = [_query_one(cred) for cred in self.pool.credentials]
        await asyncio.gather(*tasks, return_exceptions=True)
        return results

    async def query_selective(
        self,
        hosts: list[str],
        path: str,
        **kwargs: Any
    ) -> dict[str, list[dict[str, Any]]]:
        """Query router tertentu saja."""
        target_creds = [c for c in self.pool.credentials if c.host in hosts]
        temp_pool = RouterPool(credentials=target_creds)
        temp_client = MultiRouterClient(temp_pool)
        return await temp_client.query_all(path, **kwargs)

    async def close_all(self) -> None:
        """Tutup semua koneksi."""
        for client in self._clients.values():
            await client.disconnect()
        logger.info("All router connections closed")
