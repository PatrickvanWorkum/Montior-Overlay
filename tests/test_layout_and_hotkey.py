"""Layout normalisation.

Run with: .venv\\Scripts\\python.exe tests\\test_layout_and_hotkey.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from monitor_overlay.layout import METRIC_IDS, default_layout, normalize_layout


def test_normalize_keeps_order_and_fills_gaps() -> None:
    raw = [
        {"id": "ram", "color": "#123456", "new_line": True, "font_size": 20},
        {"id": "fps"},
        {"id": "nope"},
        {"id": "fps"},
    ]
    result = normalize_layout(raw)
    assert [block["id"] for block in result][:2] == ["ram", "fps"]
    assert {block["id"] for block in result} == set(METRIC_IDS)
    ram = next(block for block in result if block["id"] == "ram")
    assert ram["color"] == "#123456"
    assert ram["new_line"] is True
    assert ram["font_size"] == 20
    assert default_layout()[0]["id"] == "fps"
    print("layout normalize ok")


if __name__ == "__main__":
    test_normalize_keeps_order_and_fills_gaps()
    print("\nall layout tests passed")
