"""Конфигурация EVA-Agent."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class AgentConfig:
    """Настройки запуска EVA-Agent."""

    core_url: str = field(
        default_factory=lambda: os.environ.get(
            "EVA_CORE_URL", "http://127.0.0.1:8080"
        )
    )
    agent_id: str = field(
        default_factory=lambda: os.environ.get("EVA_AGENT_ID", "")
    )
    node_id: str = field(
        default_factory=lambda: os.environ.get("EVA_NODE_ID", "")
    )
    token: str = field(
        default_factory=lambda: os.environ.get("EVA_AGENT_TOKEN", "")
    )
    platform: str = field(
        default_factory=lambda: os.environ.get("EVA_PLATFORM", "windows")
    )
    agent_version: str = field(
        default_factory=lambda: os.environ.get("EVA_AGENT_VERSION", "0.1.0a1")
    )
    telemetry_interval: float = field(
        default_factory=lambda: float(
            os.environ.get("EVA_TELEMETRY_INTERVAL", "10")
        )
    )
    telemetry_once: bool = field(
        default_factory=lambda: _env_bool("EVA_TELEMETRY_ONCE", False)
    )
    wait_for_approval: bool = field(
        default_factory=lambda: _env_bool("EVA_WAIT_FOR_APPROVAL", True)
    )
    registration_poll_interval: float = field(
        default_factory=lambda: float(
            os.environ.get("EVA_REGISTRATION_POLL_INTERVAL", "5")
        )
    )
    ws_reconnect: bool = field(
        default_factory=lambda: _env_bool("EVA_WS_RECONNECT", True)
    )
    ws_reconnect_min: float = field(
        default_factory=lambda: float(
            os.environ.get("EVA_WS_RECONNECT_MIN", "1")
        )
    )
    ws_reconnect_max: float = field(
        default_factory=lambda: float(
            os.environ.get("EVA_WS_RECONNECT_MAX", "60")
        )
    )