"""Validate browser messages before any device or provider state changes."""

import json

MAX_BYTES = 16384
EMPTY = {"/state", "/devices", "/frame", "/clear", "/stop"}
SCHEMAS = {
    "/start": ({"driver": str}, ()),
    "/mic": ({"on": bool, "commands": bool, "device": (int, type(None))}, ("on",)),
    "/run": ({"text": str, "delay": bool}, ("text",)),
    "/routing": ({"enable": bool, "provider": str, "remember": bool, "key": str}, ("enable",)),
}
SCHEMAS["/jev"] = SCHEMAS["/routing"]


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate fields")
    return fields


def parse(path, raw):
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    fields, required = ({}, ()) if path in EMPTY else SCHEMAS[path]
    if (
        not isinstance(data, dict)
        or data.keys() - fields.keys()
        or not all(k in data for k in required)
    ):
        raise ValueError("Invalid fields")
    for name, value in data.items():
        spec = fields[name]
        if not isinstance(value, spec) or (type(value) is bool and spec is not bool):
            raise ValueError("Invalid field type")
        if isinstance(value, str):
            value.encode("utf-8")
    if path == "/start" and data.get("driver", "windows") not in {"windows", "desk"}:
        raise ValueError("Unknown driver")
    if path == "/run" and (
        not data["text"].strip() or len(data["text"]) > 1500 or not data["text"].isprintable()
    ):
        raise ValueError("Invalid command")
    if path == "/mic" and data.get("device") is not None and not 0 <= data["device"] <= 65535:
        raise ValueError("Invalid audio device")
    if len(data.get("key", "")) > 1000:
        raise ValueError("Invalid credential length")
    return data
