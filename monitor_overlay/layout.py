"""Default overlay metric blocks and helpers for the layout editor."""

from __future__ import annotations

from copy import deepcopy

METRIC_IDS = ("fps", "cpu", "gpu", "ram", "disk", "net", "app", "clock")

DEFAULT_BLOCKS: list[dict] = [
    {
        "id": "fps",
        "label": "FPS",
        "color": "#FF7B8A",
        "font_family": "Segoe UI",
        "font_size": 13,
        "new_line": False,
        "enabled": True,
    },
    {
        "id": "cpu",
        "label": "CPU",
        "color": "#EDE97B",
        "font_family": "Segoe UI",
        "font_size": 13,
        "new_line": False,
        "enabled": True,
    },
    {
        "id": "gpu",
        "label": "GPU",
        "color": "#4CDB6A",
        "font_family": "Segoe UI",
        "font_size": 13,
        "new_line": False,
        "enabled": True,
    },
    {
        "id": "ram",
        "label": "RAM",
        "color": "#C08CFF",
        "font_family": "Segoe UI",
        "font_size": 13,
        "new_line": False,
        "enabled": True,
    },
    {
        "id": "disk",
        "label": "DISK",
        "color": "#5CC8DB",
        "font_family": "Segoe UI",
        "font_size": 13,
        "new_line": False,
        "enabled": False,
    },
    {
        "id": "net",
        "label": "NET",
        "color": "#FFB05C",
        "font_family": "Segoe UI",
        "font_size": 13,
        "new_line": False,
        "enabled": False,
    },
    {
        "id": "app",
        "label": "APP",
        "color": "#AAB4C3",
        "font_family": "Segoe UI",
        "font_size": 13,
        "new_line": False,
        "enabled": False,
    },
    {
        "id": "clock",
        "label": "CLOCK",
        "color": "#FFFFFF",
        "font_family": "Segoe UI",
        "font_size": 13,
        "new_line": False,
        "enabled": False,
    },
]

_KNOWN = {"id", "label", "color", "font_family", "font_size", "new_line", "enabled"}


def default_layout() -> list[dict]:
    return deepcopy(DEFAULT_BLOCKS)


def normalize_layout(raw) -> list[dict]:
    """Keep known metric ids, fill missing fields, append any that were dropped."""
    defaults = {block["id"]: deepcopy(block) for block in DEFAULT_BLOCKS}
    seen: set[str] = set()
    result: list[dict] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            metric_id = str(item.get("id", "")).lower()
            if metric_id not in defaults or metric_id in seen:
                continue
            block = defaults[metric_id]
            for key in _KNOWN:
                if key in item and item[key] is not None:
                    block[key] = item[key]
            block["font_size"] = int(min(max(int(block["font_size"]), 8), 48))
            block["new_line"] = bool(block["new_line"])
            block["font_family"] = str(block["font_family"] or "Segoe UI")
            block["color"] = str(block["color"] or defaults[metric_id]["color"])
            if "enabled" in item and item["enabled"] is not None:
                block["enabled"] = bool(item["enabled"])
            else:
                block["enabled"] = None
            result.append(block)
            seen.add(metric_id)
    for block in DEFAULT_BLOCKS:
        if block["id"] not in seen:
            result.append(deepcopy(block))
    return result
