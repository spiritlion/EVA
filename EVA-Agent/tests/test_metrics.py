"""Тесты сбора метрик EVA-Agent на соответствие контрактам."""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from eva_agent.metrics import collect_capabilities, collect_telemetry

AGENT_ID = "550e8400-e29b-41d4-a716-446655440001"

CONTRACTS_DIR = Path(
    os.environ.get(
        "EVA_CONTRACTS_DIR",
        str(Path(__file__).resolve().parents[2] / "EVA-Contracts"),
    )
)


def load_schema(relative: str) -> dict:
    with (CONTRACTS_DIR / relative).open(encoding="utf-8") as file:
        return json.load(file)


def errors_for(schema: dict, payload: dict) -> list[str]:
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    return [error.message for error in validator.iter_errors(payload)]


class CapabilitiesContractTest(unittest.TestCase):
    """collect_capabilities должен соответствовать node/capabilities.schema.json."""

    @classmethod
    def setUpClass(cls):
        cls.payload = collect_capabilities(AGENT_ID)
        cls.schema = load_schema("schemas/v1/node/capabilities.schema.json")

    def test_matches_contract(self) -> None:
        self.assertEqual(errors_for(self.schema, self.payload), [])

    def test_identity_fields(self) -> None:
        self.assertEqual(self.payload["contract_version"], "1.0.0")
        self.assertEqual(self.payload["agent_id"], AGENT_ID)

    def test_cpu_and_memory_present(self) -> None:
        self.assertGreaterEqual(self.payload["cpu"]["logical_cores"], 1)
        self.assertGreater(self.payload["memory"]["total_bytes"], 0)

    def test_platform_fields(self) -> None:
        self.assertIn("os", self.payload["platform"])
        self.assertIn("architecture", self.payload["platform"])


class TelemetryContractTest(unittest.TestCase):
    """collect_telemetry должен соответствовать node/telemetry.schema.json."""

    @classmethod
    def setUpClass(cls):
        cls.schema = load_schema("schemas/v1/node/telemetry.schema.json")

    def test_matches_contract(self) -> None:
        payload = collect_telemetry(AGENT_ID, 1)
        self.assertEqual(errors_for(self.schema, payload), [])

    def test_sequence_number_preserved(self) -> None:
        self.assertEqual(collect_telemetry(AGENT_ID, 7)["sequence_number"], 7)

    def test_cpu_usage_in_range(self) -> None:
        usage = collect_telemetry(AGENT_ID, 1)["cpu"]["usage_percent"]
        self.assertGreaterEqual(usage, 0)
        self.assertLessEqual(usage, 100)

    def test_memory_non_negative(self) -> None:
        memory = collect_telemetry(AGENT_ID, 1)["memory"]
        self.assertGreaterEqual(memory["used_bytes"], 0)
        self.assertGreaterEqual(memory["available_bytes"], 0)


if __name__ == "__main__":
    unittest.main()