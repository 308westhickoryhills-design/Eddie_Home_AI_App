import math
import re
import time

from .engine import Failure

BLOCK = re.compile(
    r"pump|garage|gate|inverter|alarm|lock|heater|furnace|boiler|motor|valve|door|relay|charger|outlet|breaker|siren",
    re.IGNORECASE,
)
CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
DEFAULT_ROOM = {
    "enabled": False,
    "satellite": "",
    "pause": False,
    "pause_players": [],
    "presence": [],
    "noise": "",
    "noise_threshold": -45,
    "quiet_minutes": 10,
    "mode": "monitor",
    "shutdown": [],
    "quiet_start": "22:00",
    "quiet_end": "07:00",
    "snooze_until": 0,
}


def check(condition, message="Select valid, approved devices in this room."):
    if not condition:
        raise Failure(message)


def text_id(value):
    return isinstance(value, str) and 0 < len(value) <= 256 and value.isprintable()


def numeric(value, low, high):
    return type(value) in (int, float) and low <= value <= high and math.isfinite(value)


def safe_control(item):
    return (
        item.get("exposed") is True
        and item.get("control") is True
        and item.get("group") is not True
        and item.get("platform") != "group"
        and isinstance(item.get("id"), str)
        and re.fullmatch(r"(?:light|media_player)\.[a-z0-9_]+", item["id"])
        and not BLOCK.search(item["id"] + " " + str(item.get("name", "")))
    )


def allowed_media(item, satellite_devices, pause=False):
    required = 16385 if pause else 256
    return (
        safe_control(item)
        and item["id"].startswith("media_player.")
        and item.get("group") is False
        and bool(item.get("device"))
        and item["device"] not in satellite_devices
        and type(item.get("features")) is int
        and item["features"] & required == required
    )


def validate_profile(area, value, inventory, access):
    check(text_id(area), "Choose a registered room.")
    check(
        isinstance(value, dict) and value.keys() == DEFAULT_ROOM.keys(),
        "Incomplete room settings. Refresh and try again.",
    )
    for flag in ("enabled", "pause"):
        check(type(value[flag]) is bool)
    check(value["mode"] in ("monitor", "ask", "auto"))
    check(type(value["quiet_minutes"]) is int and 1 <= value["quiet_minutes"] <= 120)
    check(numeric(value["noise_threshold"], -120, 0))
    check(numeric(value["snooze_until"], 0, time.time() + 7 * 24 * 3600 + 60))
    for key in ("quiet_start", "quiet_end"):
        check(isinstance(value[key], str) and CLOCK.fullmatch(value[key]))
    check(text_id(value["satellite"]), "Choose a voice satellite.")
    satellite = inventory.get("sats", {}).get(value["satellite"], {})
    check(satellite.get("area_id") == area, "Choose a satellite in this room.")
    entities = inventory.get("entities", {})
    satellite_devices = {
        item.get("device") for item in inventory.get("sats", {}).values()
    }

    def entity(key, perm):
        check(text_id(key))
        item = entities.get(key, {})
        check(
            item.get("area_id") == area
            and item.get("exposed") is True
            and access.get(key) == perm
            and isinstance(item.get("id"), str)
        )
        return item

    for key in ("pause_players", "presence", "shutdown"):
        ids = value[key]
        check(isinstance(ids, list) and len(ids) <= 50 and all(text_id(x) for x in ids))
        check(len(set(ids)) == len(ids))
        for device in ids:
            if key == "presence":
                item = entity(device, "read")
                check(item["id"].startswith("binary_sensor."))
                # Occupancy, motion, presence and owner-designated generic bed sensors.
                check(item.get("kind", "") in ("", "occupancy", "motion", "presence"))
            else:
                item = entity(device, "control")
                check(safe_control(item))
                if key == "pause_players" or item["id"].startswith("media_player."):
                    check(
                        allowed_media(
                            item, satellite_devices, pause=key == "pause_players"
                        )
                    )
    check(isinstance(value["noise"], str))
    if value["noise"]:
        noise = entity(value["noise"], "read")
        check(
            noise["id"].startswith("sensor.")
            and str(noise.get("unit", "")).lower() == "dbfs"
        )
    if value["pause"]:
        check(value["pause_players"], "Select at least one supported media player.")
    if value["mode"] != "monitor":
        check(
            value["presence"],
            "Select an independent presence sensor; silence alone cannot establish vacancy.",
        )
        check(value["shutdown"], "Select what the room may turn off.")
    if value["mode"] == "auto":
        check(
            any(
                entities[key].get("kind") in ("occupancy", "presence")
                for key in value["presence"]
            ),
            "Automatic off requires at least one continuous occupancy/presence sensor; motion alone is not enough.",
        )
    return value


def safe_status(data, rooms):
    """Only brief status summaries for known profiles; discard unrecognized payloads."""
    if not isinstance(data, dict):
        return {}
    result = {}
    for key in rooms:
        entry = data.get(key)
        if not isinstance(entry, dict):
            continue
        status = entry.get("status")
        if isinstance(status, str) and status.isprintable():
            result[key] = {"status": status[:160]}
    return result
