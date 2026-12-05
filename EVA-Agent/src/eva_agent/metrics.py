"""Сбор аппаратных метрик устройства для EVA-Agent.

Формирует структуры строго по контрактам EVA-Contracts:
* capabilities — статичная инвентаризация (node/capabilities);
* telemetry — динамические показатели (node/telemetry).
"""

from __future__ import annotations

import platform
from datetime import datetime, timezone

import psutil

CONTRACT_VERSION = "1.0.0"


def _now() -> str:
    """Текущее время в ISO 8601 (UTC, суффикс Z)."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _read_cpuinfo() -> dict[str, str]:
    """Читает /proc/cpuinfo (Linux), чтобы получить vendor_id и model name."""
    info: dict[str, str] = {}
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as file:
            for line in file:
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                key = key.strip()
                if key in ("vendor_id", "model name") and key not in info:
                    info[key] = value.strip()
    except OSError:
        pass
    return info


def _cpu_manufacturer_and_model() -> tuple[str | None, str | None]:
    """Best-effort определение производителя и модели CPU."""
    cpuinfo = _read_cpuinfo()
    manufacturer = cpuinfo.get("vendor_id")
    model = cpuinfo.get("model name")

    raw = (platform.processor() or "").strip()
    if not manufacturer:
        if "GenuineIntel" in raw:
            manufacturer = "Intel"
        elif "AuthenticAMD" in raw:
            manufacturer = "AMD"
    if not model:
        model = raw or None
    return manufacturer or None, model or None


def _cpu_temperature() -> float | None:
    """Температура CPU, если ОС её отдаёт (обычно Linux)."""
    getter = getattr(psutil, "sensors_temperatures", None)
    if getter is None:
        return None
    try:
        sensors = getter()
    except Exception:
        return None
    for name in ("coretemp", "k10temp", "cpu_thermal", "acpitz"):
        entries = sensors.get(name)
        if entries:
            current = entries[0].current
            if current:
                return round(float(current), 1)
    return None


def _partitions():
    """Перебирает реальные разделы, пропуская недоступные."""
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        yield part, usage


def collect_capabilities(agent_id: str) -> dict:
    """Собирает статичную инвентаризацию устройства."""
    uname = platform.uname()
    manufacturer, model = _cpu_manufacturer_and_model()

    cpu: dict = {
        "architecture": uname.machine,
        "logical_cores": psutil.cpu_count(logical=True) or 1,
    }
    physical = psutil.cpu_count(logical=False)
    if physical:
        cpu["physical_cores"] = int(physical)
    if manufacturer:
        cpu["manufacturer"] = manufacturer
    if model:
        cpu["model"] = model
    frequency = psutil.cpu_freq()
    if frequency:
        mhz = frequency.max or frequency.current
        if mhz:
            cpu["frequency_mhz"] = round(float(mhz), 1)

    memory = {"total_bytes": int(psutil.virtual_memory().total)}

    storage = [
        {
            "device_id": part.device or part.mountpoint,
            "type": part.fstype or "unknown",
            "total_bytes": int(usage.total),
        }
        for part, usage in _partitions()
    ]

    payload: dict = {
        "contract_version": CONTRACT_VERSION,
        "agent_id": agent_id,
        "collected_at": _now(),
        "platform": {
            "os": uname.system,
            "os_version": uname.version or uname.release,
            "architecture": uname.machine,
        },
        "cpu": cpu,
        "memory": memory,
    }
    if storage:
        payload["storage"] = storage
    return payload


def collect_telemetry(agent_id: str, sequence_number: int) -> dict:
    """Собирает динамические показатели устройства."""
    memory = psutil.virtual_memory()

    cpu: dict = {
        "usage_percent": round(float(psutil.cpu_percent(interval=0.1)), 1)
    }
    temperature = _cpu_temperature()
    if temperature is not None:
        cpu["temperature_celsius"] = temperature

    storage = [
        {
            "device_id": part.device or part.mountpoint,
            "available_bytes": int(usage.free),
        }
        for part, usage in _partitions()
    ]

    payload: dict = {
        "contract_version": CONTRACT_VERSION,
        "agent_id": agent_id,
        "collected_at": _now(),
        "sequence_number": sequence_number,
        "cpu": cpu,
        "memory": {
            "used_bytes": int(memory.used),
            "available_bytes": int(memory.available),
        },
    }
    if storage:
        payload["storage"] = storage
    return payload