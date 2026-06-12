"""Static PNG snapshot of the impact map -- pure standard library.

CI has no browser, but a merge-request comment with an inline image lands far
harder than a link. This module renders the impact subgraph with a
deterministic layout (module wedges around the changed core, rings by call
depth) onto an RGB raster and encodes the PNG itself with ``zlib`` + ``struct``.
No Pillow, no matplotlib, no canvas.
"""
from __future__ import annotations

import math
import struct
import zlib

# Matches the interactive map's palette so the two renders read as one family.
PALETTE = [
    (255, 107, 107), (255, 217, 61), (107, 203, 119), (77, 150, 255),
    (199, 128, 250), (255, 159, 67), (38, 208, 206), (243, 104, 224),
    (163, 203, 56), (95, 134, 255), (255, 111, 145), (0, 210, 211),
    (255, 168, 1), (123, 237, 159), (236, 204, 104), (112, 161, 255),
]
TIER_RGB = {
    "CRITICAL": (255, 84, 104),
    "HIGH": (255, 159, 67),
    "MEDIUM": (255, 212, 121),
    "LOW": (77, 208, 123),
}
BG_TOP = (11, 16, 34)
BG_BOTTOM = (5, 6, 12)
GOLDEN = 0.6180339887498949


def module_of(file_path: str) -> str:
    parts = str(file_path or "?").split("/")
    return "/".join(parts[:2]) if len(parts) >= 2 else (parts[0] or "?")


# --------------------------------------------------------------------------- #
# Layout: module wedges, depth rings
# --------------------------------------------------------------------------- #
def layout(nodes: "list[dict]", width: int, height: int) -> "dict[int, tuple[float, float]]":
    """Deterministic positions: seeds at the center, everything else placed in
    its module's angular wedge at a radius set by call depth."""
    cx, cy = width / 2.0, height / 2.0
    max_depth = max((n["depth"] for n in nodes), default=1) or 1
    ring_step = (min(width, height) * 0.5 - 70) / max_depth

    counts: "dict[str, int]" = {}
    for n in nodes:
        if not n["seed"]:
            counts[module_of(n["file"])] = counts.get(module_of(n["file"]), 0) + 1
    mods = sorted(counts, key=lambda m: -counts[m])
    total = sum(counts.values()) or 1
    gap = 0.06
    span = 2 * math.pi - gap * max(1, len(mods))
    start = -math.pi / 2
    sector: "dict[str, tuple[float, float]]" = {}
    for m in mods:
        width_ang = span * counts[m] / total
        sector[m] = (start, width_ang)
        start += width_ang + gap

    seen_in_mod: "dict[str, int]" = {}
    pos: "dict[int, tuple[float, float]]" = {}
    seeds = [n for n in nodes if n["seed"]]
    for i, n in enumerate(seeds):
        ang = i * 2 * math.pi / max(1, len(seeds))
        r = 0 if len(seeds) == 1 else 26
        pos[n["id"]] = (cx + r * math.cos(ang), cy + r * math.sin(ang))
    for n in nodes:
        if n["seed"]:
            continue
        m = module_of(n["file"])
        k = seen_in_mod.get(m, 0)
        seen_in_mod[m] = k + 1
        a0, wa = sector[m]
        frac = ((k * GOLDEN) % 1.0)
        ang = a0 + frac * wa
        jitter = (((n["id"] * 2654435761) % 1000) / 1000.0 - 0.5) * ring_step * 0.55
        radius = 70 + n["depth"] * ring_step + jitter
        pos[n["id"]] = (cx + radius * math.cos(ang), cy + radius * math.sin(ang))
    return pos


# --------------------------------------------------------------------------- #
# Raster primitives (RGB float-free, src-over with computed alpha)
# --------------------------------------------------------------------------- #
class Raster:
    def __init__(self, width: int, height: int) -> None:
        self.w, self.h = width, height
        self.px = bytearray(width * height * 3)
        for y in range(height):
            t = y / max(1, height - 1)
            r = int(BG_TOP[0] + (BG_BOTTOM[0] - BG_TOP[0]) * t)
            g = int(BG_TOP[1] + (BG_BOTTOM[1] - BG_TOP[1]) * t)
            b = int(BG_TOP[2] + (BG_BOTTOM[2] - BG_TOP[2]) * t)
            row = bytes((r, g, b)) * width
            self.px[y * width * 3:(y + 1) * width * 3] = row

    def blend(self, x: int, y: int, rgb: "tuple[int, int, int]", a: float) -> None:
        if a <= 0 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        i = (y * self.w + x) * 3
        px = self.px
        ia = 1.0 - a
        px[i] = int(px[i] * ia + rgb[0] * a)
        px[i + 1] = int(px[i + 1] * ia + rgb[1] * a)
        px[i + 2] = int(px[i + 2] * ia + rgb[2] * a)

    def disc(self, cx: float, cy: float, radius: float, rgb, alpha: float, soft: float = 1.5) -> None:
        r_out = radius + soft
        for y in range(int(cy - r_out), int(cy + r_out) + 1):
            for x in range(int(cx - r_out), int(cx + r_out) + 1):
                d = math.hypot(x - cx, y - cy)
                if d <= radius:
                    self.blend(x, y, rgb, alpha)
                elif d <= r_out:
                    self.blend(x, y, rgb, alpha * (1 - (d - radius) / soft))

    def glow(self, cx: float, cy: float, radius: float, rgb, alpha: float) -> None:
        for y in range(int(cy - radius), int(cy + radius) + 1):
            for x in range(int(cx - radius), int(cx + radius) + 1):
                d = math.hypot(x - cx, y - cy)
                if d <= radius:
                    f = 1 - d / radius
                    self.blend(x, y, rgb, alpha * f * f)

    def ring(self, cx: float, cy: float, radius: float, thickness: float, rgb, alpha: float) -> None:
        r_out = radius + thickness
        for y in range(int(cy - r_out) - 1, int(cy + r_out) + 2):
            for x in range(int(cx - r_out) - 1, int(cx + r_out) + 2):
                d = math.hypot(x - cx, y - cy)
                if radius <= d <= r_out:
                    self.blend(x, y, rgb, alpha)

    def line(self, x0: float, y0: float, x1: float, y1: float, rgb, alpha: float) -> None:
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0)))
        for s in range(steps + 1):
            t = s / steps
            self.blend(int(x0 + (x1 - x0) * t), int(y0 + (y1 - y0) * t), rgb, alpha)

    def rect(self, x0: int, y0: int, x1: int, y1: int, rgb, alpha: float) -> None:
        for y in range(y0, y1):
            for x in range(x0, x1):
                self.blend(x, y, rgb, alpha)

    def to_png(self) -> bytes:
        raw = bytearray()
        stride = self.w * 3
        for y in range(self.h):
            raw.append(0)  # filter type 0 per scanline
            raw += self.px[y * stride:(y + 1) * stride]

        def chunk(kind: bytes, data: bytes) -> bytes:
            return (struct.pack(">I", len(data)) + kind + data
                    + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(bytes(raw), 7))
                + chunk(b"IEND", b""))


# --------------------------------------------------------------------------- #
# Render
# --------------------------------------------------------------------------- #
def render_snapshot(graph: dict, width: int = 1100, height: int = 740) -> bytes:
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    meta = graph.get("meta", {})
    raster = Raster(width, height)
    if not nodes:
        return raster.to_png()

    mods = sorted({module_of(n["file"]) for n in nodes})
    mod_color = {m: PALETTE[i % len(PALETTE)] for i, m in enumerate(
        sorted(mods, key=lambda m: -sum(1 for n in nodes if module_of(n["file"]) == m)))}

    degree: "dict[int, int]" = {}
    for e in edges:
        degree[e["source"]] = degree.get(e["source"], 0) + 1
        degree[e["target"]] = degree.get(e["target"], 0) + 1
    max_deg = max(degree.values(), default=1)

    pos = layout(nodes, width, height)
    by_id = {n["id"]: n for n in nodes}

    for e in edges:
        s, t = pos.get(e["source"]), pos.get(e["target"])
        if not s or not t:
            continue
        col = mod_color[module_of(by_id[e["target"]]["file"])]
        raster.line(s[0], s[1], t[0], t[1], col, 0.10)

    ordered = sorted(nodes, key=lambda n: (n["seed"], degree.get(n["id"], 0)))
    for n in ordered:
        x, y = pos[n["id"]]
        col = (255, 224, 138) if n["seed"] else mod_color[module_of(n["file"])]
        r = (13.0 if n["seed"] else 3.5) + 8.0 * math.sqrt(degree.get(n["id"], 0) / max_deg)
        raster.glow(x, y, r * 2.4, col, 0.30)
        raster.disc(x, y, r, col, 0.95)
        if n["seed"]:
            raster.ring(x, y, r + 2.5, 2.0, (255, 255, 255), 0.9)
        elif n.get("untested"):
            raster.ring(x, y, r + 1.5, 1.2, (255, 176, 32), 0.85)

    tier = (meta.get("risk") or {}).get("tier", "")
    raster.rect(0, 0, width, 5, TIER_RGB.get(tier, (90, 110, 200)), 0.95)
    return raster.to_png()


def write_snapshot(graph: dict, out_path: str, width: int = 1100, height: int = 740) -> None:
    with open(out_path, "wb") as handle:
        handle.write(render_snapshot(graph, width, height))
