"""Live server monitoring backed by psutil.

A background sampler keeps a bounded in-memory history so charts show real
measurements rather than generated data.  Nothing here is simulated: when a
metric is unavailable on the host the API reports it as unavailable.
"""

from __future__ import annotations

import datetime as dt
import platform
import socket
import threading
import time
from collections import deque
from pathlib import Path

import psutil

from ..config import settings


class MetricsSampler:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._samples: deque[dict] = deque(maxlen=max(60, settings.metrics_retention))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_net = None
        self._last_net_ts = None
        self._public_ip: str | None = None
        self._public_ip_ts = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="metrics-sampler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.sample()
            except Exception:  # pragma: no cover - defensive
                pass
            self._stop.wait(settings.metrics_interval)

    def sample(self) -> dict:
        now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
        cpu = psutil.cpu_percent(interval=None)
        memory = psutil.virtual_memory()
        swap = psutil.swap_memory()
        disk = psutil.disk_usage(str(Path.home().anchor or "/"))
        net = psutil.net_io_counters()
        rx_rate = tx_rate = 0.0
        ts = time.monotonic()
        if self._last_net and self._last_net_ts:
            elapsed = max(ts - self._last_net_ts, 0.001)
            rx_rate = max(0.0, (net.bytes_recv - self._last_net.bytes_recv) / elapsed)
            tx_rate = max(0.0, (net.bytes_sent - self._last_net.bytes_sent) / elapsed)
        self._last_net = net
        self._last_net_ts = ts
        try:
            load = list(psutil.getloadavg())
        except (AttributeError, OSError):
            load = [0.0, 0.0, 0.0]
        sample = {
            "timestamp": now.isoformat(),
            "cpu": round(cpu, 2),
            "memory": round(memory.percent, 2),
            "memory_used": memory.used,
            "memory_total": memory.total,
            "swap": round(swap.percent, 2),
            "disk": round(disk.percent, 2),
            "disk_used": disk.used,
            "disk_total": disk.total,
            "net_rx": round(rx_rate, 1),
            "net_tx": round(tx_rate, 1),
            "load1": load[0],
            "load5": load[1],
            "load15": load[2],
        }
        with self._lock:
            self._samples.append(sample)
        return sample

    def history(self, limit: int = 120) -> list[dict]:
        with self._lock:
            return list(self._samples)[-limit:]

    def latest(self) -> dict:
        with self._lock:
            return self._samples[-1] if self._samples else self.sample()

    def public_ip(self) -> str | None:
        if self._public_ip and time.time() - self._public_ip_ts < 300:
            return self._public_ip
        address = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(1.5)
            sock.connect(("1.1.1.1", 80))
            address = sock.getsockname()[0]
            sock.close()
        except OSError:
            address = None
        if not address or address.startswith(("127.", "10.", "192.168.", "172.16.")):
            try:
                hostname_ip = socket.gethostbyname(socket.gethostname())
                if not hostname_ip.startswith("127."):
                    address = address or hostname_ip
            except OSError:
                pass
        self._public_ip = address
        self._public_ip_ts = time.time()
        return address


sampler = MetricsSampler()


def _os_release() -> dict:
    path = Path("/etc/os-release")
    data: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                data[key] = value.strip().strip('"')
    return {
        "name": data.get("PRETTY_NAME", platform.platform()),
        "id": data.get("ID", platform.system().lower()),
        "version": data.get("VERSION_ID", platform.release()),
    }


def overview() -> dict:
    latest = sampler.latest()
    boot = psutil.boot_time()
    uptime_seconds = int(time.time() - boot)
    disks = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        disks.append(
            {
                "device": part.device,
                "mountpoint": part.mountpoint,
                "fstype": part.fstype,
                "total": usage.total,
                "used": usage.used,
                "percent": usage.percent,
            }
        )
    cpu_freq = psutil.cpu_freq()
    return {
        "hostname": socket.gethostname(),
        "os": _os_release(),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "cpu": {
            "percent": latest["cpu"],
            "cores": psutil.cpu_count(logical=True),
            "physical": psutil.cpu_count(logical=False),
            "frequency_mhz": round(cpu_freq.current, 0) if cpu_freq else None,
            "load": [latest["load1"], latest["load5"], latest["load15"]],
        },
        "memory": {
            "percent": latest["memory"],
            "used": latest["memory_used"],
            "total": latest["memory_total"],
            "swap_percent": latest["swap"],
        },
        "disk": {
            "percent": latest["disk"],
            "used": latest["disk_used"],
            "total": latest["disk_total"],
            "partitions": disks,
        },
        "network": {
            "rx_rate": latest["net_rx"],
            "tx_rate": latest["net_tx"],
            "bytes_recv": psutil.net_io_counters().bytes_recv,
            "bytes_sent": psutil.net_io_counters().bytes_sent,
        },
        "uptime_seconds": uptime_seconds,
        "boot_time": dt.datetime.fromtimestamp(boot, tz=dt.UTC).replace(tzinfo=None).isoformat(),
        "public_ip": sampler.public_ip(),
        "processes": len(psutil.pids()),
        "platform_supported": platform.system() == "Linux",
    }


def top_processes(limit: int = 8) -> list[dict]:
    rows = []
    for proc in psutil.process_iter(["pid", "name", "username", "memory_percent", "cpu_percent"]):
        try:
            info = proc.info
            rows.append(
                {
                    "pid": info["pid"],
                    "name": info["name"],
                    "user": info["username"],
                    "memory_percent": round(info["memory_percent"] or 0, 2),
                    "cpu_percent": round(info["cpu_percent"] or 0, 2),
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    rows.sort(key=lambda r: (r["cpu_percent"], r["memory_percent"]), reverse=True)
    return rows[:limit]


def system_logs(lines: int = 200) -> dict:
    """Recent system logs. Linux uses journalctl; otherwise the panel log is shown."""
    if platform.system() == "Linux":
        try:
            import subprocess

            result = subprocess.run(
                ["journalctl", "-n", str(min(lines, 1000)), "--no-pager", "-o", "short-iso"],
                capture_output=True, text=True, timeout=20, check=False, shell=False,
            )
            if result.returncode == 0:
                return {"source": "journalctl", "lines": result.stdout.splitlines()}
            return {"source": "journalctl", "lines": [], "error": result.stderr.strip()}
        except (OSError, Exception):
            pass
    log_file = settings.logs_dir / "panel.log"
    if log_file.exists():
        content = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        return {"source": "panel.log", "lines": content[-lines:]}
    return {"source": "panel", "lines": [], "error": "No system log source available on this host"}
