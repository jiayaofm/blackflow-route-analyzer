"""One bounded, read-only sample of the PC rogue_6 run. No addresses in output."""
import datetime
import hashlib
import json
import re
from pathlib import Path
import struct
import sys
import time

BUILD = "814b3bc4344cc46df5d1e0b5817acb41510f46d22e611c509688e9829e660c81"
PLAYER_CLASS = 0x8CDC360  # PlayerData type info, IL2CPP v29, pinned build only


class Unavailable(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Unavailable(reason)


class Reader:
    def __init__(self, api, handle, base):
        self.api, self.h, self.base = api, handle, base

    def read(self, addr, fmt):
        size = struct.calcsize("<" + fmt)
        require(65536 <= addr < 2**47, "invalid-reference")
        raw, error, got = self.api._read(self.h, addr, size)
        require(raw is not None and got == size, "read-failed-" + str(error))
        return struct.unpack("<" + fmt, raw)[0]

    def ptr(self, addr):
        return self.read(addr, "Q")

    def num(self, addr):
        return self.read(addr, "i")

    def flag(self, addr):
        value = self.read(addr, "B")
        require(value in (0, 1), "invalid-bool")
        return bool(value)

    def string(self, p):
        result = self.api._decode_il2cpp_string(self.h, p)
        require(result.get("ok") and "\ufffd" not in result["value"], "invalid-string")
        return result["value"]

    def check(self, p, name):
        require(p and self.api._class_name(self.h, p).get("value") == name, "expected-" + name)
        return p

    def obj(self, addr, name):
        return self.check(self.ptr(addr), name)

    def current(self):
        cls = self.ptr(self.base + PLAYER_CLASS)
        require(self.api._decode_cstring(self.h, self.ptr(cls + 16)).get("value") == "PlayerData",
                "player-class")
        parent = self.ptr(cls + 0x58)
        require(self.api._decode_cstring(self.h, self.ptr(parent + 16)).get("value") == "Singleton`1",
                "player-parent")
        player = self.obj(self.ptr(parent + 0xb8), "PlayerData")
        model = self.obj(player + 32, "PlayerDataModel")
        rlv2 = self.obj(model + 0x128, "PlayerRoguelikeV2")
        return self.obj(rlv2 + 16, "CurrentData")

    def dictionary(self, addr, target, integer=False, *, int_values=False):
        d = self.obj(addr, "Dictionary`2")
        entries = self.ptr(d + 24)
        count, free = self.num(d + 32), self.num(d + 40)
        version = self.num(d + 44)
        require(0 <= free <= count <= 512, "dictionary-count")
        if count:
            require(entries and count <= self.ptr(entries + 24) <= 2048, "dictionary-capacity")
        result = {}
        for j in range(count):
            row = entries + 32 + j * 24
            if self.num(row) < 0:
                continue
            key = self.num(row + 8) if integer else self.string(self.ptr(row + 8))
            require(key not in result, "duplicate-key")
            result[key] = self.num(row + 16) if int_values else self.obj(row + 16, target)
        require(len(result) == count - free and version == self.num(d + 44), "dictionary-changed")
        return result

    def relics(self, cur):
        inv = self.obj(cur + 32, "Inventory")
        rows = []
        for key, p in self.dictionary(inv + 16, "Relic").items():
            ident = self.string(self.ptr(p + 24))
            require(ident and key == self.string(self.ptr(p + 16)) and self.num(p+32) >= 0, "relic-id")
            rows.append(dict(key=key, id=ident, count=self.num(p+32), layer=self.num(p+36),
                             used=self.flag(p+48)))
        return rows

    def goods(self, cur):
        module = self.obj(cur + 64, "Module")
        scrap = self.obj(module + 112, "GridZoneScrapInfo")
        vehicle = self.ptr(scrap + 16)
        active, walking = None, None
        if vehicle:
            self.check(vehicle, "GridZoneCurrMoveTypeInfo")
            walking = self.flag(vehicle + 24)
            if not walking and self.ptr(vehicle + 16):
                active = self.string(self.ptr(vehicle + 16))
        items = []
        for key, p in self.dictionary(scrap + 24, "ScrapInventoryInfo").items():
            inst = self.string(self.ptr(p+16))
            ident = self.string(self.ptr(p+24))
            require(inst and ident and inst == key, "scrap-key")
            items.append(dict(key=inst, id=ident, value=self.num(p+32), useCnt=self.num(p+36),
                              equipped=False if walking else (inst == active if active else None)))
        return dict(walking=walking, active=active, items=items, limit=self.num(scrap+32))

    def xy(self, pos):
        x, y = self.num(pos+16), self.num(pos+20)
        require(abs(x) <= 1024 and abs(y) <= 1024, "coordinate")
        return [x, y]

    def lines(self, node):
        lines = self.ptr(node + 24)
        if not lines:
            return []
        self.check(lines, "List`1")
        length, array = self.num(lines+24), self.ptr(lines+16)
        require(0 <= length <= 64 and (not length or length <= self.ptr(array+24)), "line-count")
        result = []
        for j in range(length):
            line = self.obj(array+32+j*8, "RoguelikeNodeLine")
            if self.num(line+24) == 0:
                result.append(self.xy(line))
        return result

    def visible_attachments(self, node, encounter=False, story=False):
        """Return visible IDs only. A missing/unreadable list is not an empty one."""
        from memory_map import MARKER_IDS, ENDING2_ID, PUZZLE_ID
        try:
            # PlayerRoguelikeNode.attach, List<string> in the pinned build.
            items = self.obj(node + 0x38, "List`1")
            version = self.num(items + 28)
            length = self.num(items + 24)
            require(0 <= length <= 32, "attach-count")
            array = self.ptr(items + 16)
            if length:
                require(array and length <= self.ptr(array + 24) <= 512, "attach-capacity")
            visible = set()
            for i in range(length):
                value = self.obj(array + 32 + i * 8, "String")
                require(0 < self.num(value + 16) <= 128, "attach-length")
                ident = self.string(value)
                require(bool(ident), "attach-empty")
                if (ident in MARKER_IDS.values() or (encounter and ident == ENDING2_ID)
                        or (story and ident == PUZZLE_ID)):
                    visible.add(ident)
            require(version == self.num(items + 28) and length == self.num(items + 24)
                    and items == self.ptr(node + 0x38), "attach-changed")
            return sorted(visible)
        except Unavailable:
            # An optional marker failure must not discard a usable map.
            return None

    def visible_roamer(self, flag):
        """Occupancy of a shown tile. Do not inspect the encounter or its stage."""
        try:
            content = self.ptr(flag + 16)
            if not content:
                return False
            self.check(content, "GridMapZoneNodeContentData")
            occupant = self.ptr(content + 16)
            if occupant:
                self.check(occupant, "GridMapNodeSavageData")
            require(content == self.ptr(flag + 16) and occupant == self.ptr(content + 16),
                    "occupant-changed")
            return bool(occupant)
        except Unavailable:
            return None

    def visible_domain(self, module, rows):
        """Current Weather overlay only. Never derive a radius from difficulty."""
        try:
            weather = self.obj(module + 120, "Weather")
            def text(offset):
                p = self.ptr(weather + offset)
                return self.string(self.check(p, "String")) if p else ""
            main, sub, eye = text(16), text(24), text(32)
            if not main and not sub and not eye and not self.ptr(weather + 40):
                return {"present": False}
            require(not main or re.fullmatch(r"rogue_6_weather_\d+(?:_[abc])?",main), "weather-main")
            require(not sub or re.fullmatch(r"rogue_6_subweather_\d+",sub), "weather-sub")
            shown = {str(n["key"]) for n in rows if n["shown"] is True}
            require(not eye or eye in shown, "weather-eye")
            area = self.dictionary(weather+40, None, int_values=True) if self.ptr(weather+40) else None
            if not main and not sub and not eye and not area:
                return {"present": False}
            return dict(present=True, main=main, sub=sub, eye=eye,
                        area={k:v for k,v in area.items() if k in shown} if area is not None else None)
        except Unavailable:
            return None

    def originium(self, cur):
        # PlayerRoguelikeV2.CurrentData.player.property.gold, not account currency.
        # Optional, like domain information. A missing property is not a zero balance.
        try:
            player = self.obj(cur + 16, "PlayerStatus")
            prop = self.obj(player + 24, "Properties")
            # Hp is an inline pair of ints in this build. The next field after
            # gold is squad capacity and can also look like a plausible balance.
            value = self.num(prop + 40)
            return value if 0 <= value <= 999 else None
        except Unavailable:
            return None

    def grid(self, cur):
        from memory_map import STORY, STORY_HIDDEN
        module = self.obj(cur + 64, "Module")
        grid = self.obj(module + 104, "GridMapData")
        ap = self.num(grid+24)
        require(0 <= ap <= 10000, "ap")
        cursor = self.obj(self.obj(cur + 16, "PlayerStatus") + 32, "NodePosition")
        zone = self.num(cursor+16)
        pos = self.xy(self.obj(cursor+24, "RoguelikeNodePosition"))
        dungeon = self.obj(cur+24, "PlayerRoguelikeV2Dungeon")
        zones = self.dictionary(dungeon+16, "PlayerRoguelikeV2Zone", True)
        require(zone in zones, "zone-missing")
        z = zones[zone]
        zone_id = self.string(self.ptr(z+16))
        states = self.dictionary(grid+16, "GridMapZoneData")
        stage = states.get(str(zone)) or states.get(zone_id)
        require(stage, "grid-zone-missing")
        flags = self.dictionary(stage+16, "GridMapZoneNodeData")
        nodes = []
        for key, p in self.dictionary(z+24, "PlayerRoguelikeNode", True).items():
            xy = self.xy(self.obj(p+16, "RoguelikeNodePosition"))
            f = flags.get(str(key))
            shown = self.flag(f+28) if f else None
            if shown is not True and xy != pos:
                continue
            visibility = self.num(p+88) if shown else None
            visible = visibility == 0
            event = self.num(p+32) if visible else None
            nodes.append(dict(key=key, xy=xy, lines=self.lines(p), shown=shown,
                              visibility=visibility, state=self.num(f+24) if f else None,
                              attach=self.visible_attachments(
                                  p, encounter=event == 0x20,
                                  story=zone_id == "zone_5" and event in (STORY, STORY_HIDDEN)
                              ) if shown is True else None,
                              roamer=self.visible_roamer(f) if shown is True else None,
                              type=event,
                              sub=self.num(p+36) if visible else None))
        require(nodes and any(n["xy"] == pos for n in nodes), "grid-incomplete")
        return dict(zone=zone, zoneId=zone_id, ap=ap, cursor=pos, nodes=nodes,
                    weather=self.visible_domain(module, nodes), stateCount=len(flags))

    def sample(self):
        cur = self.current()
        game = self.obj(cur + 40, "Game")
        require(self.string(self.ptr(game+24)) == "rogue_6", "wrong-theme")
        data = dict(grade=self.num(game+36), theme="rogue_6", originium=self.originium(cur))
        for key, read in (("map", self.grid), ("goods", self.goods), ("relics", self.relics)):
            try:
                data[key] = dict(status="ok", value=read(cur))
            except Unavailable as exc:
                data[key] = dict(status="unknown", reason=str(exc))
        return (cur, game, self.read(game+72, "q")), data


def capture():
    import memory_relic_collector as c
    pid = c.memory_probe.find_process("Arknights.exe")
    require(pid, "game-not-running")
    before = c._process_identity(pid)
    require(before.get('startedAt') and Path(before.get('path') or '').name.lower() == 'arknights.exe',
            'process-identity')
    handle = c._open(pid)
    require(handle, "access-denied")
    try:
        mod = c._module(pid, 'GameAssembly.dll')
        require(mod and mod.get('path'), 'module')
        with open(mod['path'], 'rb') as fp:
            digest = hashlib.sha256()
            for chunk in iter(lambda: fp.read(1024 * 1024), b""):
                digest.update(chunk)
            require(digest.hexdigest() == BUILD, "unsupported-build")
        reader = Reader(c, handle, int(mod["base"], 16))
        first = reader.sample()
        time.sleep(.04)
        second = reader.sample()
        require(first == second and before == c._process_identity(pid)
                and mod == c._module(pid, 'GameAssembly.dll'), "changed-retry")
        identity, data = second
        if identity[2] > 0:
            data['session'] = hashlib.sha256(str((before['startedAt'], identity)).encode()).hexdigest()[:16]
        ready = sum(data[k]["status"] == "ok" for k in ("map", "goods", "relics"))
        data.update(status="ok" if ready == 3 else "partial" if ready else "unknown",
                    sampledAt=datetime.datetime.now().astimezone().isoformat(timespec="seconds"))
        return data
    finally:
        c._close(handle)


def read_run():
    try:
        return capture()
    except Unavailable as exc:
        return dict(status="unknown", reason=str(exc))
    except (OSError, ValueError, ImportError, AttributeError):
        return dict(status="unknown", reason="client-unavailable")


if __name__ == "__main__":
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    payload = json.dumps(read_run(), ensure_ascii=True)
    if len(sys.argv) == 2:
        import uuid
        token = uuid.UUID(sys.argv[1]).hex
        with Path(__file__).with_name("run-" + token + ".tmp").open("x", encoding="ascii") as out:
            out.write(payload)
    else:
        print(payload)
