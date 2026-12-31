"""Multi-Location IoT Air Quality Monitoring Node Manager.

Phase 24 Guarantees:
  - Each location node owns a unique node_id, human label, independent telemetry,
    connectivity status, last_seen timestamp, and independent emergency state.
  - Database queries & CSV exports isolate readings strictly by location_id.
  - Simulated demonstration nodes are always tagged node_type='simulated' and
    prefix SIM_ so they are never presented as deployed physical stations.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from backend.automation.engine import AutomationEngine
from backend.config import Settings
from backend.database.db import Database, utc_now_iso
from backend.services.sensor_validator import validate_sensor_payload


class MultiLocationManager:
    """Tracks isolated per-node telemetry, emergency state, and stats across monitoring nodes."""

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db

    def ingest_node_telemetry(
        self,
        *,
        node_id: str,
        label: str,
        room_name: str,
        raw_payload: dict[str, Any],
        transport: str = "mqtt",
        node_type: str = "simulated",
        online: bool = True,
    ) -> dict[str, Any]:
        """Validate, classify LED/emergency independently for one node, and persist isolated by location_id."""
        clean_id = node_id.strip()[:40]
        if not clean_id:
            raise ValueError("node_id is required")

        validated = validate_sensor_payload({**raw_payload, "location_id": clean_id})
        rules = self.db.get_rules()
        temp = validated.get("temperature_c")
        mq135_pct = validated.get("gas_relative_pct")
        mq2_pct = validated.get("mq2_relative_pct")
        gas_thresh = float(rules.get("gas_threshold_pct", 45.0))
        crit_temp = float(self.settings.critical_temp_c)
        mq2_thresh = float(self.settings.mq2_alert_pct)

        reasons: list[str] = []
        if temp is not None and float(temp) >= crit_temp:
            reasons.append(f"HIGH_TEMP ({float(temp):.1f}C >= {crit_temp:.1f}C)")
        if mq2_pct is not None and float(mq2_pct) >= mq2_thresh:
            reasons.append(f"MQ2_COMBUSTIBLE_GAS ({float(mq2_pct):.1f}% >= {mq2_thresh:.1f}% Uncal)")
        if mq135_pct is not None and float(mq135_pct) >= gas_thresh:
            reasons.append(f"MQ135_ELEVATED ({float(mq135_pct):.1f}% >= {gas_thresh:.1f}% Uncal)")

        emerg_active = bool(reasons)
        emerg_reason = " + ".join(reasons)
        is_sim = node_type == "simulated"
        led_color = AutomationEngine.evaluate_led_mode(
            {
                **validated,
                "is_simulated": is_sim,
                "esp32_connected": online,
                "emergency_active": emerg_active,
            },
            rules,
            critical_temp_c=crit_temp,
            mq2_alert_pct=mq2_thresh,
        )

        mode_val = "simulation" if is_sim else "hardware"
        now_iso = utc_now_iso()
        record = {
            "timestamp": now_iso,
            "mode": mode_val,
            "location_id": clean_id,
            "temperature_c": validated.get("temperature_c"),
            "humidity_pct": validated.get("humidity_pct"),
            "gas_raw": validated.get("gas_raw"),
            "gas_relative_pct": validated.get("gas_relative_pct"),
            "mq2_raw": validated.get("mq2_raw"),
            "mq2_relative_pct": validated.get("mq2_relative_pct"),
            "motion_detected": validated.get("motion_detected", False),
            "sound_detected": validated.get("sound_detected", False),
            "fan_on": False,
            "light_on": False,
            "buzzer_on": emerg_active,
            "auto_mode": True,
            "esp32_connected": online,
            "led_color": led_color,
            "sensor_health": validated.get("sensor_health", {}),
        }
        self.db.insert_reading(record)
        self.db.upsert_location(
            clean_id,
            label,
            room_name,
            transport,
            online,
            node_type=node_type,
            emergency_active=emerg_active,
            emergency_reason=emerg_reason,
            latest_snapshot={
                "temperature_c": validated.get("temperature_c"),
                "humidity_pct": validated.get("humidity_pct"),
                "gas_raw": validated.get("gas_raw"),
                "mq2_raw": validated.get("mq2_raw"),
                "motion_detected": validated.get("motion_detected"),
                "led_color": led_color,
                "is_simulated": is_sim,
                "timestamp": now_iso,
            },
        )
        return {
            "node_id": clean_id,
            "label": label,
            "node_type": node_type,
            "online": online,
            "emergency_active": emerg_active,
            "emergency_reason": emerg_reason,
            "led_color": led_color,
            "latest": validated,
        }

    def create_demo_simulated_nodes(self) -> list[dict[str, Any]]:
        """Populate three clearly labelled simulated monitoring locations without claiming physical sensors."""
        samples = [
            (
                "SIM_NODE_01",
                "Room 1 Bench (Simulated Node)",
                "Lab Room 1",
                {"temperature_c": 26.8, "humidity_pct": 52.0, "gas_raw": 620, "mq2_raw": 490, "motion_detected": False},
                True,
            ),
            (
                "SIM_NODE_02",
                "Corridor East (Simulated Node)",
                "Corridor East",
                {"temperature_c": 29.4, "humidity_pct": 58.0, "gas_raw": 840, "mq2_raw": 520, "motion_detected": True},
                True,
            ),
            (
                "SIM_NODE_03",
                "Server Closet (Simulated Node — Alert)",
                "Server Closet",
                {"temperature_c": 40.5, "humidity_pct": 44.0, "gas_raw": 2250, "mq2_raw": 2680, "motion_detected": False},
                True,
            ),
        ]
        results = []
        for nid, lbl, rname, payload, on in samples:
            results.append(
                self.ingest_node_telemetry(
                    node_id=nid,
                    label=lbl,
                    room_name=rname,
                    raw_payload=payload,
                    transport="simulated_mqtt",
                    node_type="simulated",
                    online=on,
                )
            )
        return results

    def node_summary(self, node_id: str) -> dict[str, Any]:
        since_iso = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        stats = self.db.get_stats_since(since_iso, location_id=node_id)
        history = self.db.get_history(limit=30, location_id=node_id)
        nodes = [n for n in self.db.list_locations() if n["node_id"] == node_id]
        return {
            "node": nodes[0] if nodes else None,
            "stats_1h": stats,
            "history": history,
        }
