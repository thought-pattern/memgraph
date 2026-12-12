"""
Lightweight monitor for standalone Memgraph instances.

Provides background and one-shot storage info monitoring.
Similar to ClusterMonitor but for single-instance deployments.
"""

import threading
import time
from typing import Any

from neo4j import GraphDatabase


class StandaloneMonitor:
    """Monitor for a standalone Memgraph instance.

    Usage::

        monitor = StandaloneMonitor(
            host="127.0.0.1",
            port=7687,
            storage_info=["vertex_count", "edge_count", "memory_res", "memory_limit"],
            interval=10,
        )
        with monitor:
            # ... run workload (background thread logs periodically) ...

        # Or one-shot:
        info = monitor.get_storage_info()
        print(info["memory_res"])
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 7687,
        storage_info: list[str] | None = None,
        interval: float = 5.0,
    ):
        self._host = host
        self._port = port
        self._storage_fields = storage_info or []
        self._interval = interval
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._worker_active = False
        self._closed = False
        self._close_driver_on_exit = False
        self._driver_closed = False
        self._driver = GraphDatabase.driver(f"bolt://{host}:{port}", auth=("", ""))

    def get_storage_info(self) -> dict[str, Any]:
        """One-shot: query both global and per-DB SHOW STORAGE INFO and return the merged dict.

        Per-DB fields (e.g. vertex_count, edge_count) are scoped to the default
        database. Per-DB fields take precedence over global ones on key collision.
        """
        with self._driver.session() as session:
            merged: dict[str, Any] = {row["storage info"]: row["value"] for row in session.run("SHOW STORAGE INFO;")}
            for row in session.run("SHOW STORAGE INFO ON CURRENT DATABASE;"):
                merged[row["storage info"]] = row["value"]
            return merged

    def log_storage_info(self, label: str = "") -> dict[str, Any]:
        """Fetch and print storage info. Returns the info dict."""
        info = self.get_storage_info()
        prefix = f"[{label}] " if label else ""
        if self._storage_fields:
            parts = [f"{f}={info.get(f, '?')}" for f in self._storage_fields]
            print(f"{prefix}[STORAGE INFO @ {time.strftime('%H:%M:%S')}] {' '.join(parts)}")
        else:
            print(f"{prefix}[STORAGE INFO @ {time.strftime('%H:%M:%S')}] {info}")
        return info

    def _close_driver_once(self) -> None:
        with self._lock:
            if self._driver_closed:
                return
            self._driver_closed = True
        self._driver.close()

    def _monitor_loop(self) -> None:
        try:
            while not self._stop_event.is_set():
                try:
                    self.log_storage_info()
                except Exception as e:
                    print(f"[STORAGE INFO ERROR] {e}")
                self._stop_event.wait(self._interval)
        finally:
            should_close = False
            with self._lock:
                self._worker_active = False
                if self._close_driver_on_exit:
                    should_close = True
            if should_close:
                self._close_driver_once()

    def start(self) -> None:
        """Start background monitoring thread."""
        if not self._storage_fields:
            return
        with self._lock:
            if self._closed:
                raise RuntimeError("Cannot start StandaloneMonitor after stop()")
            if self._thread is not None and (self._worker_active or self._thread.is_alive()):
                return
            self._stop_event.clear()
            thread = threading.Thread(target=self._monitor_loop, daemon=True)
            self._thread = thread
            self._worker_active = True
            try:
                thread.start()
            except Exception:
                self._thread = None
                self._worker_active = False
                raise
        print(f"[StandaloneMonitor] Started (fields: {self._storage_fields}, interval: {self._interval}s)")

    def stop(self) -> None:
        """Stop background monitoring and close driver."""
        with self._lock:
            self._closed = True
            self._stop_event.set()
            thread = self._thread

        if thread is not None:
            thread.join(timeout=5)

        should_close = False
        still_active = False
        with self._lock:
            if self._thread is not None and self._worker_active:
                self._close_driver_on_exit = True
                still_active = True
            else:
                thread_to_reap = self._thread
                self._thread = None
                should_close = True

        if still_active:
            print("[StandaloneMonitor] Stop requested; worker still querying, deferring driver close")
            return

        if thread_to_reap is not None:
            thread_to_reap.join()

        if should_close:
            self._close_driver_once()
        print("[StandaloneMonitor] Stopped")

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()
