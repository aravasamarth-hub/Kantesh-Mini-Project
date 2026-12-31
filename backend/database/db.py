"""SQLite persistence layer for SmartRoom-AI."""

import csv
import io
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


DEFAULT_RULES: dict[str, Any] = {
    "gas_ventilation_enabled": True,
    "gas_threshold_pct": 45.0,
    "gas_hysteresis_pct": 8.0,
    "temp_fan_enabled": True,
    "temp_threshold_c": 30.0,
    "temp_hysteresis_c": 1.5,
    "motion_light_enabled": True,
    "light_timeout_seconds": 45,
    "clap_light_enabled": True,
    "buzzer_alert_enabled": True,
    "schedule_enabled": False,
    "schedule_start": "07:00",
    "schedule_end": "23:00",
}


DEFAULT_PREFERENCES: dict[str, Any] = {
    "language": "auto",
    "address_as": "Sir",
    "voice_gender": "male",
    "speech_speed": 1.0,
    "volume": 0.9,
    "tts_enabled": True,
    "online_tts_opt_in": True,
    "mic_muted": False,
    "privacy_mode": False,
    "private_chat": False,
    "continuous_listening": False,
    "followup_window_s": 15,
    "mic_sensitivity": 1.0,
    "online_stt_opt_in": False,
    "ai_mode": "",
    "preferred_provider": "",
    "ai_fallback_enabled": None,
    "ai_allow_paid_fallback": None,
    "require_laptop_confirm": True,
}


_INT_DEFAULT_0 = "INTEGER NOT NULL DEFAULT 0"
_DEFAULT_ROOM_NAME = "Room 1 (Kantesh SmartRoom)"


def _build_stats_filters(mode: str | None, location_id: str | None) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    values: list[Any] = []
    if mode:
        clauses.append(" AND mode = ?")
        values.append(mode)
    if location_id:
        clauses.append(" AND location_id = ?")
        values.append(location_id)
    return "".join(clauses), values


def _count_motion_rising_edges(motion_rows: list[Any]) -> int:
    motion_events = 0
    prev_m = 0
    for mr in motion_rows:
        cur_m = 1 if mr[0] else 0
        if cur_m == 1 and prev_m == 0:
            motion_events += 1
        prev_m = cur_m
    return motion_events


def _round_optional(val: Any) -> float | None:
    return round(float(val), 1) if val is not None else None


def _int_optional(val: Any) -> int | None:
    return int(val) if val is not None else None


class Database:
    """Thread-safe SQLite database manager for sensor history, rules, alerts, and logs."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._prefs_cache: dict[str, Any] | None = None
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sensor_readings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    temperature_c REAL,
                    humidity_pct REAL,
                    gas_raw INTEGER,
                    gas_relative_pct REAL,
                    motion_detected INTEGER NOT NULL DEFAULT 0,
                    sound_detected INTEGER NOT NULL DEFAULT 0,
                    fan_on INTEGER NOT NULL DEFAULT 0,
                    light_on INTEGER NOT NULL DEFAULT 0,
                    buzzer_on INTEGER NOT NULL DEFAULT 0,
                    auto_mode INTEGER NOT NULL DEFAULT 1,
                    esp32_connected INTEGER NOT NULL DEFAULT 0,
                    sensor_health_json TEXT NOT NULL DEFAULT '{}'
                );

                CREATE INDEX IF NOT EXISTS idx_sensor_readings_ts
                    ON sensor_readings(timestamp DESC);

                CREATE TABLE IF NOT EXISTS automation_rules (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    rules_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    code TEXT NOT NULL,
                    message TEXT NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0,
                    acknowledged_at TEXT
                );

                CREATE TABLE IF NOT EXISTS voice_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    source TEXT NOT NULL,
                    language TEXT NOT NULL,
                    transcript TEXT NOT NULL,
                    intent TEXT NOT NULL,
                    reply TEXT NOT NULL,
                    action_taken TEXT
                );

                CREATE TABLE IF NOT EXISTS device_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    device TEXT NOT NULL,
                    command TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    success INTEGER NOT NULL,
                    detail TEXT
                );

                CREATE TABLE IF NOT EXISTS user_preferences (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    prefs_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS personal_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mem_key TEXT NOT NULL UNIQUE,
                    category TEXT NOT NULL,
                    mem_value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notification_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message_preview TEXT NOT NULL,
                    detail TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS notification_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    sent INTEGER NOT NULL DEFAULT 0,
                    sent_at TEXT
                );

                CREATE TABLE IF NOT EXISTS notification_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    last_report_bucket TEXT DEFAULT '',
                    last_report_ts TEXT DEFAULT '',
                    missed_report_count INTEGER NOT NULL DEFAULT 0,
                    emergency_active INTEGER NOT NULL DEFAULT 0,
                    last_emergency_sent_ts TEXT DEFAULT '',
                    last_emergency_reason TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    triggered INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS location_nodes (
                    node_id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    room_name TEXT NOT NULL,
                    transport TEXT NOT NULL DEFAULT 'serial',
                    online INTEGER NOT NULL DEFAULT 0,
                    last_seen TEXT NOT NULL
                );
                """
            )
            # Safe additive migrations for Phase 8+ telemetry columns
            Database._ensure_migration_columns(conn)
            Database._seed_default_records(conn)

    @staticmethod
    def _ensure_migration_columns(conn: sqlite3.Connection) -> None:
        existing_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(sensor_readings)").fetchall()
        }
        phase8_cols = {
            "mq_mv": "INTEGER",
            "mq_diag": "TEXT",
            "mq2_raw": "INTEGER",
            "mq2_relative_pct": "REAL",
            "mq2_diag": "TEXT",
            "led_color": "TEXT NOT NULL DEFAULT 'NORMAL'",
            "location_id": "TEXT NOT NULL DEFAULT 'room_1'",
            "pir_ready": _INT_DEFAULT_0,
            "light_auto": "INTEGER NOT NULL DEFAULT 1",
            "auto_off_rem_s": _INT_DEFAULT_0,
            "relay_commanded": _INT_DEFAULT_0,
            "relay_contact_state": "TEXT NOT NULL DEFAULT 'UNKNOWN'",
            "relay_dry_test": "INTEGER NOT NULL DEFAULT 1",
        }
        for col_name, col_def in phase8_cols.items():
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE sensor_readings ADD COLUMN {col_name} {col_def};")

        nst_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(notification_state)").fetchall()
        }
        if "emergency_acknowledged" not in nst_cols:
            conn.execute(
                f"ALTER TABLE notification_state ADD COLUMN emergency_acknowledged {_INT_DEFAULT_0};"
            )

        loc_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(location_nodes)").fetchall()
        }
        for col_name, col_def in {
            "node_type": "TEXT NOT NULL DEFAULT 'hardware'",
            "emergency_active": _INT_DEFAULT_0,
            "emergency_reason": "TEXT NOT NULL DEFAULT ''",
            "latest_json": "TEXT NOT NULL DEFAULT '{}'",
        }.items():
            if col_name not in loc_cols:
                conn.execute(f"ALTER TABLE location_nodes ADD COLUMN {col_name} {col_def};")

    @staticmethod
    def _seed_default_records(conn: sqlite3.Connection) -> None:
        if not conn.execute("SELECT id FROM automation_rules WHERE id = 1").fetchone():
            conn.execute(
                "INSERT INTO automation_rules (id, rules_json, updated_at) VALUES (1, ?, ?)",
                (json.dumps(DEFAULT_RULES), utc_now_iso()),
            )
        if not conn.execute("SELECT id FROM user_preferences WHERE id = 1").fetchone():
            conn.execute(
                "INSERT INTO user_preferences (id, prefs_json, updated_at) VALUES (1, ?, ?)",
                (json.dumps(DEFAULT_PREFERENCES), utc_now_iso()),
            )
        if conn.execute("SELECT COUNT(*) FROM personal_memories").fetchone()[0] == 0:
            seed = [
                ("user_name", "profile", "Sir"),
                ("preferred_language", "preference", "auto"),
                ("selected_voice", "preference", "male"),
                ("preferred_video_platform", "preference", "youtube"),
                ("favorite_music", "music", "lofi instrumental focus"),
                ("frequent_apps", "apps", ""),
            ]
            for k, cat, val in seed:
                conn.execute(
                    "INSERT INTO personal_memories (mem_key, category, mem_value, updated_at) VALUES (?, ?, ?, ?)",
                    (k, cat, val, utc_now_iso()),
                )
        if not conn.execute("SELECT id FROM notification_state WHERE id = 1").fetchone():
            conn.execute(
                "INSERT INTO notification_state (id, updated_at) VALUES (1, ?)",
                (utc_now_iso(),),
            )
        loc = conn.execute("SELECT node_id, label FROM location_nodes WHERE node_id = 'room_1'").fetchone()
        station_label = "NODE_01 — Physical Monitoring Station"
        if not loc:
            conn.execute(
                "INSERT INTO location_nodes (node_id, label, room_name, transport, online, last_seen) VALUES (?, ?, ?, ?, ?, ?)",
                ("room_1", station_label, _DEFAULT_ROOM_NAME, "serial", 0, utc_now_iso()),
            )
        elif loc["label"] == _DEFAULT_ROOM_NAME:
            conn.execute(
                "UPDATE location_nodes SET label = ?, room_name = ? WHERE node_id = 'room_1'",
                (station_label, _DEFAULT_ROOM_NAME),
            )

    def insert_reading(self, reading: dict[str, Any]) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO sensor_readings (
                    timestamp, mode, temperature_c, humidity_pct,
                    gas_raw, gas_relative_pct, motion_detected, sound_detected,
                    fan_on, light_on, buzzer_on, auto_mode, esp32_connected,
                    sensor_health_json, mq_mv, mq_diag, mq2_raw, mq2_relative_pct, mq2_diag,
                    led_color, location_id, pir_ready, light_auto,
                    auto_off_rem_s, relay_commanded, relay_contact_state, relay_dry_test
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reading.get("timestamp") or utc_now_iso(),
                    reading.get("mode", "simulation"),
                    reading.get("temperature_c"),
                    reading.get("humidity_pct"),
                    reading.get("gas_raw"),
                    reading.get("gas_relative_pct"),
                    int(bool(reading.get("motion_detected", False))),
                    int(bool(reading.get("sound_detected", False))),
                    int(bool(reading.get("fan_on", False))),
                    int(bool(reading.get("light_on", False))),
                    int(bool(reading.get("buzzer_on", False))),
                    int(bool(reading.get("auto_mode", True))),
                    int(bool(reading.get("esp32_connected", False))),
                    json.dumps(reading.get("sensor_health", {})),
                    reading.get("mq_mv"),
                    reading.get("mq_diag"),
                    reading.get("mq2_raw"),
                    reading.get("mq2_relative_pct"),
                    reading.get("mq2_diag"),
                    str(reading.get("led_color", "NORMAL")),
                    str(reading.get("location_id", "room_1")),
                    int(bool(reading.get("pir_ready", False))),
                    int(bool(reading.get("light_auto", True))),
                    int(reading.get("auto_off_rem_s") or 0),
                    int(bool(reading.get("relay_commanded", False))),
                    str(reading.get("relay_contact_state", "UNKNOWN")),
                    int(bool(reading.get("relay_dry_test", True))),
                ),
            )
            return int(cur.lastrowid)

    def get_history(
        self, limit: int = 120, mode: str | None = None, location_id: str | None = None
    ) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 1000))
        clauses: list[str] = []
        params: list[Any] = []
        if mode:
            clauses.append("mode = ?")
            params.append(mode)
        if location_id:
            clauses.append("location_id = ?")
            params.append(location_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM sensor_readings {where_sql} ORDER BY id DESC LIMIT ?",
                tuple(params),
            ).fetchall()
        result = []
        for r in reversed(rows):
            d = dict(r)
            d["motion_detected"] = bool(d["motion_detected"])
            d["sound_detected"] = bool(d["sound_detected"])
            d["fan_on"] = bool(d["fan_on"])
            d["light_on"] = bool(d["light_on"])
            d["buzzer_on"] = bool(d["buzzer_on"])
            d["auto_mode"] = bool(d["auto_mode"])
            d["esp32_connected"] = bool(d["esp32_connected"])
            d["pir_ready"] = bool(d.get("pir_ready", 0))
            d["light_auto"] = bool(d.get("light_auto", 1))
            d["relay_commanded"] = bool(d.get("relay_commanded", 0))
            d["relay_dry_test"] = bool(d.get("relay_dry_test", 1))
            d["sensor_health"] = json.loads(d.pop("sensor_health_json", "{}"))
            result.append(d)
        return result

    def export_history_csv(
        self, limit: int = 1000, mode: str | None = None, location_id: str | None = None
    ) -> str:
        rows = self.get_history(limit=limit, mode=mode, location_id=location_id)
        buf = io.StringIO()
        fieldnames = [
            "id",
            "timestamp",
            "location_id",
            "mode",
            "temperature_c",
            "humidity_pct",
            "gas_raw",
            "mq2_raw",
            "mq_mv",
            "mq_diag",
            "motion_detected",
            "pir_ready",
            "light_on",
            "light_auto",
            "auto_off_rem_s",
            "relay_commanded",
            "relay_contact_state",
            "relay_dry_test",
            "led_color",
            "esp32_connected",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        return buf.getvalue()

    def get_rules(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT rules_json FROM automation_rules WHERE id = 1"
            ).fetchone()
        if not row:
            return dict(DEFAULT_RULES)
        merged = dict(DEFAULT_RULES)
        merged.update(json.loads(row["rules_json"]))
        return merged

    def update_rules(self, updates: dict[str, Any]) -> dict[str, Any]:
        current = self.get_rules()
        for k, v in updates.items():
            if k in DEFAULT_RULES:
                current[k] = v
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE automation_rules SET rules_json = ?, updated_at = ? WHERE id = 1",
                (json.dumps(current), utc_now_iso()),
            )
        return current

    def create_alert(
        self, severity: str, code: str, message: str, deduplicate_unacked: bool = True
    ) -> int | None:
        with self._lock, self._connect() as conn:
            if deduplicate_unacked:
                existing = conn.execute(
                    "SELECT id FROM alerts WHERE code = ? AND acknowledged = 0 LIMIT 1",
                    (code,),
                ).fetchone()
                if existing:
                    return None
            cur = conn.execute(
                "INSERT INTO alerts (timestamp, severity, code, message) VALUES (?, ?, ?, ?)",
                (utc_now_iso(), severity, code, message),
            )
            return int(cur.lastrowid)

    def get_alerts(self, limit: int = 50, only_unacked: bool = False) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 500))
        with self._lock, self._connect() as conn:
            if only_unacked:
                rows = conn.execute(
                    "SELECT * FROM alerts WHERE acknowledged = 0 ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM alerts ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            {**dict(r), "acknowledged": bool(r["acknowledged"])}
            for r in rows
        ]

    def acknowledge_alert(self, alert_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE alerts SET acknowledged = 1, acknowledged_at = ? WHERE id = ? AND acknowledged = 0",
                (utc_now_iso(), alert_id),
            )
            return cur.rowcount > 0

    def add_voice_history(
        self,
        source: str,
        language: str,
        transcript: str,
        intent: str,
        reply: str,
        action_taken: str | None = None,
    ) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO voice_history (
                    timestamp, source, language, transcript, intent, reply, action_taken
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (utc_now_iso(), source, language, transcript, intent, reply, action_taken),
            )
            return int(cur.lastrowid)

    def get_voice_history(self, limit: int = 40) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 200))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM voice_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def log_device_action(
        self,
        actor: str,
        device: str,
        command: str,
        mode: str,
        success: bool,
        detail: str = "",
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO device_audit_log (
                    timestamp, actor, device, command, mode, success, detail
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (utc_now_iso(), actor, device, command, mode, int(bool(success)), detail),
            )

    def clear_voice_history(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM voice_history")
            return int(cur.rowcount)

    def list_memories(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, mem_key, category, mem_value, updated_at FROM personal_memories ORDER BY category, mem_key"
            ).fetchall()
        return [dict(r) for r in rows]

    def upsert_memory(self, mem_key: str, category: str, mem_value: str) -> dict[str, Any]:
        clean_key = mem_key.strip().lower().replace(" ", "_")[:64]
        clean_cat = category.strip().lower()[:32] or "general"
        if any(bad in clean_key for bad in ("password", "api_key", "secret", "token", "audio_raw")):
            raise ValueError("Refusing to store sensitive credentials or raw audio in personal memory.")
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO personal_memories (mem_key, category, mem_value, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(mem_key) DO UPDATE SET
                    category = excluded.category,
                    mem_value = excluded.mem_value,
                    updated_at = excluded.updated_at
                """,
                (clean_key, clean_cat, mem_value.strip()[:500], now),
            )
            row = conn.execute(
                "SELECT id, mem_key, category, mem_value, updated_at FROM personal_memories WHERE mem_key = ?",
                (clean_key,),
            ).fetchone()
        return dict(row)

    def delete_memory(self, memory_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM personal_memories WHERE id = ?", (memory_id,))
            return cur.rowcount > 0

    def get_preferences(self) -> dict[str, Any]:
        with self._lock:
            if self._prefs_cache is not None:
                return dict(self._prefs_cache)
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT prefs_json FROM user_preferences WHERE id = 1"
                ).fetchone()
            merged = dict(DEFAULT_PREFERENCES)
            if row:
                merged.update(json.loads(row["prefs_json"]))
            self._prefs_cache = dict(merged)
            return merged

    def update_preferences(self, updates: dict[str, Any]) -> dict[str, Any]:
        current = self.get_preferences()
        for k, v in updates.items():
            if k in DEFAULT_PREFERENCES:
                current[k] = v
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE user_preferences SET prefs_json = ?, updated_at = ? WHERE id = 1",
                (json.dumps(current), utc_now_iso()),
            )
            self._prefs_cache = dict(current)
        return current

    def get_audit_log(self, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 200))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM device_audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{**dict(r), "success": bool(r["success"])} for r in rows]

    # --- Phase 9-14: Stats, Notifications, Queue, Reminders, Multi-Location ---

    def get_stats_since(
        self, since_iso: str, mode: str | None = None, location_id: str | None = None
    ) -> dict[str, Any]:
        extra_sql, extra_tail = _build_stats_filters(mode, location_id)
        params = [since_iso, *extra_tail]
        with self._lock, self._connect() as conn:
            row = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS count,
                    AVG(temperature_c) AS avg_temp,
                    MIN(temperature_c) AS min_temp,
                    MAX(temperature_c) AS max_temp,
                    AVG(humidity_pct) AS avg_hum,
                    MAX(gas_raw) AS max_mq135,
                    MAX(gas_relative_pct) AS max_mq135_pct,
                    MAX(mq2_raw) AS max_mq2,
                    MAX(mq2_relative_pct) AS max_mq2_pct,
                    SUM(motion_detected) AS motion_samples
                FROM sensor_readings
                WHERE timestamp >= ?{extra_sql}
                """,
                tuple(params),
            ).fetchone()
            last_motion = conn.execute(
                f"SELECT timestamp FROM sensor_readings WHERE motion_detected = 1{extra_sql} ORDER BY id DESC LIMIT 1",
                tuple(extra_tail),
            ).fetchone()
            motion_rows = conn.execute(
                f"SELECT motion_detected FROM sensor_readings WHERE timestamp >= ?{extra_sql} ORDER BY id ASC",
                tuple(params),
            ).fetchall()
            last_valid = conn.execute(
                f"SELECT timestamp, temperature_c, humidity_pct, gas_raw, mq2_raw FROM sensor_readings WHERE esp32_connected = 1{extra_sql} ORDER BY id DESC LIMIT 1",
                tuple(extra_tail),
            ).fetchone()

        return {
            "count": int(row["count"] or 0),
            "avg_temp": _round_optional(row["avg_temp"]),
            "min_temp": _round_optional(row["min_temp"]),
            "max_temp": _round_optional(row["max_temp"]),
            "avg_hum": _round_optional(row["avg_hum"]),
            "max_mq135": _int_optional(row["max_mq135"]),
            "max_mq135_pct": _round_optional(row["max_mq135_pct"]),
            "max_mq2": _int_optional(row["max_mq2"]),
            "max_mq2_pct": _round_optional(row["max_mq2_pct"]),
            "motion_samples": int(row["motion_samples"] or 0),
            "motion_events": _count_motion_rising_edges(motion_rows),
            "last_motion_ts": last_motion["timestamp"] if last_motion else None,
            "last_valid": dict(last_valid) if last_valid else None,
        }

    def get_notification_state(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM notification_state WHERE id = 1").fetchone()
        return dict(row) if row else {
            "last_report_bucket": "",
            "last_report_ts": "",
            "missed_report_count": 0,
            "emergency_active": 0,
            "emergency_acknowledged": 0,
            "last_emergency_sent_ts": "",
            "last_emergency_reason": "",
        }

    def update_notification_state(self, **fields: Any) -> dict[str, Any]:
        allowed = {
            "last_report_bucket",
            "last_report_ts",
            "missed_report_count",
            "emergency_active",
            "emergency_acknowledged",
            "last_emergency_sent_ts",
            "last_emergency_reason",
        }
        clean = {k: v for k, v in fields.items() if k in allowed}
        if not clean:
            return self.get_notification_state()
        clean["updated_at"] = utc_now_iso()
        sets = ", ".join(f"{k} = ?" for k in clean)
        vals = list(clean.values())
        with self._lock, self._connect() as conn:
            conn.execute(f"UPDATE notification_state SET {sets} WHERE id = 1", vals)
        return self.get_notification_state()

    def record_notification(
        self, category: str, severity: str, status: str, preview: str, detail: str = ""
    ) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO notification_logs (timestamp, category, severity, status, message_preview, detail)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (utc_now_iso(), category, severity, status, preview[:320], detail[:320]),
            )
            return int(cur.lastrowid)

    def get_notification_logs(self, limit: int = 40) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 200))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM notification_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def enqueue_notification(self, category: str, severity: str, payload: dict[str, Any]) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO notification_queue (created_at, category, severity, payload_json, sent)
                VALUES (?, ?, ?, ?, 0)
                """,
                (utc_now_iso(), category, severity, json.dumps(payload)),
            )
            return int(cur.lastrowid)

    def get_pending_notifications(self, limit: int = 500) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM notification_queue WHERE sent = 0 ORDER BY id ASC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json", "{}"))
            out.append(d)
        return out

    def mark_notifications_sent(self, ids: list[int]) -> None:
        if not ids:
            return
        now = utc_now_iso()
        placeholders = ",".join("?" for _ in ids)
        with self._lock, self._connect() as conn:
            conn.execute(
                f"UPDATE notification_queue SET sent = 1, sent_at = ? WHERE id IN ({placeholders})",
                [now, *ids],
            )

    def add_reminder(self, title: str, due_at_iso: str) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO reminders (title, due_at, created_at, triggered) VALUES (?, ?, ?, 0)",
                (title[:160], due_at_iso, utc_now_iso()),
            )
            return int(cur.lastrowid)

    def list_reminders(self, include_triggered: bool = False) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            q = "SELECT * FROM reminders" + ("" if include_triggered else " WHERE triggered = 0") + " ORDER BY due_at ASC"
            rows = conn.execute(q).fetchall()
        return [{**dict(r), "triggered": bool(r["triggered"])} for r in rows]

    def mark_reminder_triggered(self, reminder_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE reminders SET triggered = 1 WHERE id = ?", (reminder_id,))

    def upsert_location(
        self,
        node_id: str,
        label: str,
        room_name: str,
        transport: str,
        online: bool,
        *,
        node_type: str = "hardware",
        emergency_active: bool = False,
        emergency_reason: str = "",
        latest_snapshot: dict[str, Any] | None = None,
    ) -> None:
        snap_str = json.dumps(latest_snapshot or {})
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO location_nodes (
                    node_id, label, room_name, transport, online, last_seen,
                    node_type, emergency_active, emergency_reason, latest_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(node_id) DO UPDATE SET
                    label = excluded.label,
                    room_name = excluded.room_name,
                    transport = excluded.transport,
                    online = excluded.online,
                    last_seen = excluded.last_seen,
                    node_type = excluded.node_type,
                    emergency_active = excluded.emergency_active,
                    emergency_reason = excluded.emergency_reason,
                    latest_json = excluded.latest_json
                """,
                (
                    node_id,
                    label,
                    room_name,
                    transport,
                    int(bool(online)),
                    utc_now_iso(),
                    node_type,
                    int(bool(emergency_active)),
                    emergency_reason[:240],
                    snap_str,
                ),
            )

    def list_locations(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM location_nodes ORDER BY node_id ASC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["online"] = bool(d.get("online"))
            d["emergency_active"] = bool(d.get("emergency_active"))
            try:
                d["latest"] = json.loads(d.pop("latest_json", "{}") or "{}")
            except Exception:
                d["latest"] = {}
            out.append(d)
        return out
