"""Convert a consistent local sample to an editable candidate. No raw addresses."""
import json
from pathlib import Path
import sys
import threading

from memory_run import read_run
from memory_map import map_candidate
from movement_rules import describe
from item_effects import CATALOG, RELIC_IDS

LOCK = threading.Lock()
NAMES = Path(__file__).with_name("data") / "memory_names.json"


def format_snapshot(data):
    if data.get("theme") != "rogue_6" or data.get("status") not in ("ok", "partial"):
        return {"status": "unknown", "reason": data.get("reason") or next(
            (data[k]["reason"] for k in ("map","goods","relics") if data.get(k,{}).get("reason")), "no-run")}
    names = json.loads(NAMES.read_text(encoding="utf-8"))["names"]
    out = {key: data.get(key) for key in ("sampledAt", "session", "grade")}
    cash = data.get("originium")
    out["originium"] = cash if type(cash) is int and 0 <= cash <= 999 else None
    errors = {}
    inventory = data.get("relics")
    relics = inventory.get("value") if isinstance(inventory, dict) and inventory.get("status") == "ok" else None
    for key in ("map", "goods", "relics"):
        part = data.get(key) or {}
        if not isinstance(part, dict):
            errors[key] = "invalid-" + key
            continue
        if part.get("status") != "ok":
            errors[key] = part.get("reason", "unknown")
            continue
        try:
            value = part["value"]
            if key == "map":
                out[key] = map_candidate(value, data["grade"], relics)
                continue
            rows = value if key == "relics" else value["items"]
            items = []
            for row in rows:
                ident = row["id"]
                if key == "relics":
                    kind = ("band" if ident.startswith("rogue_6_band_") else
                            "trigger" if ident.startswith("rogue_6_end_3_relic_trigger_") else
                            "relic" if ident.startswith("rogue_6_relic_") else "unknown")
                    extra = dict(plannerId=RELIC_IDS.get(ident))
                else:
                    kind = {"M": "move", "G": "goods", "P": "passive"}.get(
                        ident.removeprefix("rogue_6_scrap_").split("_")[0], "unknown")
                    extra = describe(ident, row) if kind == "move" else dict(remainingUses=None)
                info = CATALOG.get(ident, {})
                items.append(dict(row, name=info.get("name") or names.get(ident), kind=kind,
                                  effect=info.get("effect"), model=info.get("model"), **extra))
            out[key] = items
            if key == "goods":
                out["walking"] = value.get("walking")
                out["limit"] = value.get("limit")
        except (KeyError, TypeError, ValueError, AttributeError):
            errors[key] = "invalid-" + key
    out.update(errors=errors, status="ok" if not errors else "partial" if len(errors)<3 else "unknown")
    return out


def authorized_once():
    """Windows consent for one fixed isolated helper. No shell or browser-provided arguments."""
    import ctypes
    import subprocess
    import uuid
    import memory_probe_elevated as win
    token = uuid.uuid4().hex
    script = Path(__file__).resolve().with_name("memory_run.py")
    result = script.with_name("run-" + token + ".tmp")
    info = win.SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = win.SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = sys.executable
    info.lpParameters = subprocess.list2cmdline(["-I", "-S", "-B", str(script), token])
    info.lpDirectory = str(script.parent)
    info.nShow = 0
    if not win.shell32.ShellExecuteExW(ctypes.byref(info)):
        return dict(status="unknown", reason="cancelled" if ctypes.get_last_error() == 1223 else "launch-failed")
    try:
        if win.kernel32.WaitForSingleObject(info.hProcess, 30000) != win.WAIT_OBJECT_0:
            return dict(status="unknown", reason="timeout")
        return json.loads(result.read_text(encoding="ascii"))
    except (OSError, ValueError):
        return dict(status="unknown", reason="helper-failed")
    finally:
        win.kernel32.CloseHandle(info.hProcess)
        try:
            result.unlink(missing_ok=True)
        except OSError:
            pass


def sync(consent=False):
    if not LOCK.acquire(blocking=False):
        return dict(status="unknown", reason="busy")
    try:
        data = read_run()
        if consent and data.get("reason") == "access-denied" and sys.platform == "win32":
            data = authorized_once()
        return format_snapshot(data)
    finally:
        LOCK.release()
