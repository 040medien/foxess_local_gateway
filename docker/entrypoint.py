#!/usr/bin/env python3
"""Container entrypoint: build the daemon config from environment variables.

If /data/config.json exists it is used as-is (full control over every option).
Otherwise a config is generated from the environment variables below and
written to /data/config.generated.json for reference.

MQTT_HOST, MQTT_PORT, MQTT_USERNAME, MQTT_PASSWORD
MQTT_TOPIC_PREFIX (foxess_m1), MQTT_DISCOVERY_PREFIX (homeassistant)
RELAY_ENABLED (false)          forward the session to FoxESS Cloud as well
RELAY_UPSTREAM (8.209.116.72:14431)
INVERTER_CONTROL (true)        writable Active Power Limit (M1 firmware >= 1.80)
LISTEN_PORT (14431)
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DATA = Path(os.environ.get("DATA_DIR", "/data"))
DEFAULT_UPSTREAM = "8.209.116.72:14431"


def env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_str(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def build_config() -> dict:
    upstream = env_str("RELAY_UPSTREAM", DEFAULT_UPSTREAM)
    if ":" not in upstream:
        upstream = f"{upstream}:14431"
    upstream_ip = upstream.rsplit(":", 1)[0]
    return {
        "host": "0.0.0.0",
        "port": int(env_str("LISTEN_PORT", "14431")),
        "cert": str(DATA / "foxess-local-cloud-cert.pem"),
        "key": str(DATA / "foxess-local-cloud-key.pem"),
        "inverter_tcp_keepalive_seconds": 30,
        "relay": {
            "enabled": env_bool("RELAY_ENABLED", False),
            # The UDM DNAT hides the original destination from the container,
            # so a single upstream is used for every session.
            "fallback_to_original_destination": False,
            "skip_cert_verify": False,
            "upstreams": {upstream_ip: upstream},
        },
        "inverter_control": {"enabled": env_bool("INVERTER_CONTROL", True)},
        "mqtt": {
            "host": env_str("MQTT_HOST", ""),
            "port": int(env_str("MQTT_PORT", "1883")),
            "username": env_str("MQTT_USERNAME"),
            "password": env_str("MQTT_PASSWORD"),
            "discovery_prefix": env_str("MQTT_DISCOVERY_PREFIX", "homeassistant"),
            "topic_prefix": env_str("MQTT_TOPIC_PREFIX", "foxess_m1"),
        },
    }


def main() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    config_path = DATA / "config.json"
    if not config_path.exists():
        config = build_config()
        if not config["mqtt"]["host"]:
            print("entrypoint: WARNING: MQTT_HOST is not set; telemetry will only be logged, not sent to Home Assistant", file=sys.stderr, flush=True)
        config_path = DATA / "config.generated.json"
        redacted = json.loads(json.dumps(config))
        if redacted["mqtt"]["password"]:
            redacted["mqtt"]["password"] = "***"
        config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        config_path.chmod(0o600)
        print("entrypoint: generated config " + json.dumps(redacted), flush=True)
    os.execvp(sys.executable, [sys.executable, "-m", "foxess_local_cloud.main", "--config", str(config_path)])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
