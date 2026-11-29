#!/usr/bin/env python3
"""Build a first-person arm rig: tapered flannel sleeves, dark gloves, and
articulated fingers (4 x 3 plus a thumb). Original mesh, CC0. Godot skins it
with bone +Y along each limb and bone +Z toward the back of the hand.

Run: python3 tools/build_fp_view_arms.py
"""
from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parents[1] / "assets" / "weapons" / "cc0" / "fp_view_arms.glb"

UPPER = 0.34
FORE = 0.32
PALM = 0.072
SIDES = 16


def _norm(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-8:
        return np.array([0.0, 1.0, 0.0])
    return v / n


def quat_from_axes(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
    m = np.stack([x, y, z], axis=1)
    t = float(m[0, 0] + m[1, 1] + m[2, 2])
    if t > 0.0:
        s = np.sqrt(t + 1.0) * 2.0
        w = 0.25 * s
        qx = (m[2, 1] - m[1, 2]) / s
        qy = (m[0, 2] - m[2, 0]) / s
        qz = (m[1, 0] - m[0, 1]) / s
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2.0
        w = (m[2, 1] - m[1, 2]) / s
        qx = 0.25 * s
        qy = (m[0, 1] + m[1, 0]) / s
        qz = (m[0, 2] + m[2, 0]) / s
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2.0
        w = (m[0, 2] - m[2, 0]) / s
        qx = (m[0, 1] + m[1, 0]) / s
        qy = 0.25 * s
        qz = (m[1, 2] + m[2, 1]) / s
    else:
        s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2.0
        w = (m[1, 0] - m[0, 1]) / s
        qx = (m[0, 2] + m[2, 0]) / s
        qy = (m[1, 2] + m[2, 1]) / s
        qz = 0.25 * s
    q = np.array([qx, qy, qz, w], dtype=np.float64)
    q /= np.linalg.norm(q)
    return q


def look_y(direction: np.ndarray, z_hint: np.ndarray) -> np.ndarray:
    y = _norm(direction)
    z = z_hint - y * float(np.dot(y, z_hint))
    if float(np.linalg.norm(z)) < 1e-6:
        z = np.cross(y, np.array([1.0, 0.0, 0.0]))
    z = _norm(z)
    x = _norm(np.cross(y, z))
    z = _norm(np.cross(x, y))
    return quat_from_axes(x, y, z)


def quat_rotate(q: np.ndarray, v: np.ndarray) -> np.ndarray:
    qv = q[:3]
    uv = np.cross(qv, v)
    uuv = np.cross(qv, uv)
    return v + 2.0 * (q[3] * uv + uuv)


IDENT_Q = np.array([0.0, 0.0, 0.0, 1.0])


class Bone:
    def __init__(self, name: str, parent: "Bone | None", translation: np.ndarray, rotation: np.ndarray):
        self.name = name
        self.parent = parent
        self.translation = translation.astype(np.float64)
        self.rotation = rotation.astype(np.float64)
        self.children: list[Bone] = []
        if parent is not None:
            parent.children.append(self)
        self.index = -1

    def local_matrix(self) -> np.ndarray:
        return trs(self.translation, self.rotation)

    def global_matrix(self) -> np.ndarray:
        m = self.local_matrix()
        if self.parent is not None:
            m = self.parent.global_matrix() @ m
        return m


def trs(t: np.ndarray, q: np.ndarray) -> np.ndarray:
    x, y, z, w = q
    m = np.eye(4)
    m[0, 0] = 1 - 2 * (y * y + z * z)
    m[0, 1] = 2 * (x * y - z * w)
    m[0, 2] = 2 * (x * z + y * w)
    m[1, 0] = 2 * (x * y + z * w)
    m[1, 1] = 1 - 2 * (x * x + z * z)
    m[1, 2] = 2 * (y * z - x * w)
    m[2, 0] = 2 * (x * z - y * w)
    m[2, 1] = 2 * (y * z + x * w)
    m[2, 2] = 1 - 2 * (x * x + y * y)
    m[:3, 3] = t
    return m


class Prim:
    def __init__(self):
        self.pos: list[np.ndarray] = []
        self.nrm: list[np.ndarray] = []
        self.uv: list[np.ndarray] = []
        self.joints: list[tuple] = []
        self.weights: list[tuple] = []
        self.idx: list[int] = []

    def add_vert(self, p, n, uv, joints, weights) -> int:
        self.pos.append(np.asarray(p, dtype=np.float64))
        self.nrm.append(_norm(np.asarray(n, dtype=np.float64)))
        self.uv.append(np.asarray(uv, dtype=np.float64))
        self.joints.append(tuple(int(j) for j in joints))
        w = np.asarray(weights, dtype=np.float64)
        s = float(w.sum())
        if s <= 1e-8:
            w = np.array([1.0, 0, 0, 0])
        else:
            w = w / s
        self.weights.append(tuple(float(x) for x in w))
        return len(self.pos) - 1

    def tri(self, a, b, c):
        self.idx.extend([a, b, c])


def _outward(prim: Prim, center: np.ndarray):
    """Flip any triangle whose normal points toward center."""
    pos = prim.pos
    idx = prim.idx
    for t in range(0, len(idx), 3):
        a, b, c = idx[t], idx[t + 1], idx[t + 2]
        n = np.cross(pos[b] - pos[a], pos[c] - pos[a])
        mid = (pos[a] + pos[b] + pos[c]) / 3.0
        if float(np.dot(n, mid - center)) < 0.0:
            idx[t + 1], idx[t + 2] = c, b


def loft(prim: Prim, rings: list[tuple], joints, weights, u_scale: float, v_scale: float, v0: float):
    """rings: list of (center, x_axis, z_axis, rx, rz)."""
    sides = SIDES
    grid = []
    for ri, (center, xa, za, rx, rz) in enumerate(rings):
        row = []
        y_along = ri / max(1, len(rings) - 1)
        for s in range(sides):
            a = (s / sides) * np.pi * 2.0
            radial = np.cos(a) * xa * rx + np.sin(a) * za * rz
            p = center + radial
            n = np.cos(a) * xa * rz + np.sin(a) * za * rx
            uv = np.array([s / sides * u_scale, v0 + y_along * v_scale])
            row.append(prim.add_vert(p, n, uv, joints, weights))
        grid.append(row)
    for ri in range(len(grid) - 1):
        for s in range(sides):
            s2 = (s + 1) % sides
            a = grid[ri][s]
            b = grid[ri][s2]
            c = grid[ri + 1][s2]
            d = grid[ri + 1][s]
            prim.tri(a, d, b)
            prim.tri(b, d, c)
    return grid


def cap(prim: Prim, row: list[int], center: np.ndarray, normal: np.ndarray, outward_sign: float):
    tip = prim.add_vert(center, normal, np.array([0.5, 0.0 if outward_sign < 0 else 1.0]), (0, 0, 0, 0), (0, 0, 0, 0))
    # Copy skin from the ring so the cap follows the same bone.
    src = row[0]
    prim.joints[tip] = prim.joints[src]
    prim.weights[tip] = prim.weights[src]
    n = len(row)
    for s in range(n):
        a = row[s]
        b = row[(s + 1) % n]
        if outward_sign > 0:
            prim.tri(tip, a, b)
        else:
            prim.tri(tip, b, a)


def arm_radius(t: float) -> tuple[float, float]:
    """t is 0 at the shoulder and 1 at the wrist. Returns (rx, rz)."""
    if t < 0.12:
        k = t / 0.12
        rx = 0.060 - 0.006 * k
    elif t < 0.48:
        k = (t - 0.12) / 0.36
        rx = 0.054 - 0.006 * k
    elif t < 0.56:
        k = (t - 0.48) / 0.08
        rx = 0.048 + 0.004 * np.sin(k * np.pi)
    elif t < 0.90:
        k = (t - 0.56) / 0.34
        rx = 0.046 - 0.015 * k
    else:
        k = (t - 0.90) / 0.10
        rx = 0.031 + 0.008 * np.sin(k * np.pi)
    rz = rx * 0.84
    return float(rx), float(rz)


def build_sleeve(prim: Prim, bones: dict[str, Bone], side: str):
    sign = 1.0 if side == "r" else -1.0
    bicep = bones[f"bicep.{side}"].index
    fore = bones[f"forearm.{side}"].index
    total = UPPER + FORE
    rings_y = []
    # Denser around the elbow and the cuff.
    for t in np.linspace(0.0, 1.0, 18):
        rings_y.append(float(t))
    xa = np.array([sign, 0.0, 0.0])
    za = np.array([0.0, 0.0, 1.0])
    grid_all = []
    # One loft, but weights change, so emit per-ring and stitch manually.
    rows = []
    for t in rings_y:
        y = t * total
        rx, rz = arm_radius(t)
        # Olecranon sits on the dorsal side.
        bump = 0.010 * np.exp(-((t - 0.515) ** 2) / 0.004)
        center = np.array([0.0, y, bump])
        # Blend across a short band at the elbow so the sleeve stays one piece.
        elbow = 0.5
        band = 0.06
        if t < elbow - band:
            w = (1.0, 0.0)
            js = (bicep, fore, 0, 0)
        elif t > elbow + band:
            w = (0.0, 1.0)
            js = (bicep, fore, 0, 0)
        else:
            k = (t - (elbow - band)) / (2 * band)
            k = k * k * (3 - 2 * k)
            w = (1.0 - k, k)
            js = (bicep, fore, 0, 0)
        row = []
        for s in range(SIDES):
            a = (s / SIDES) * np.pi * 2.0
            radial = np.cos(a) * xa * rx + np.sin(a) * za * rz
            p = center + radial
            n = np.cos(a) * xa * rz + np.sin(a) * za * rx
            uv = np.array([(s / SIDES) * 5.0, t * 3.2])
            row.append(prim.add_vert(p, n, uv, js, (w[0], w[1], 0.0, 0.0)))
        rows.append(row)
    for ri in range(len(rows) - 1):
        for s in range(SIDES):
            s2 = (s + 1) % SIDES
            a, b = rows[ri][s], rows[ri][s2]
            c, d = rows[ri + 1][s2], rows[ri + 1][s]
            prim.tri(a, d, b)
            prim.tri(b, d, c)
    cap(prim, rows[0], np.array([0.0, 0.0, 0.0]), np.array([0.0, -1.0, 0.0]), -1.0)
    grid_all.append(rows)
    return rows


def squircle(a: float, rx: float, rz: float) -> tuple[float, float]:
    c = np.cos(a)
    s = np.sin(a)
    p = 2.4
    x = rx * np.sign(c) * (abs(c) ** (2.0 / p))
    z = rz * np.sign(s) * (abs(s) ** (2.0 / p))
    return float(x), float(z)


def build_palm(prim: Prim, wrist: Bone, side: str):
    sign = 1.0 if side == "r" else -1.0
    g = wrist.global_matrix()
    sections = [
        (0.00, 0.032, 0.020, 0.000),
        (0.22, 0.038, 0.022, 0.003),
        (0.50, 0.044, 0.024, 0.004),
        (0.78, 0.046, 0.022, 0.005),
        (1.00, 0.042, 0.020, 0.004),
    ]
    rows = []
    for si, (s, rx, rz, bulge) in enumerate(sections):
        y = s * PALM
        row = []
        for k in range(SIDES):
            a = (k / SIDES) * np.pi * 2.0
            x, z = squircle(a, rx, rz)
            # Thenar swell on the thumb side, dorsal knuckle ridge on +Z.
            thumb = max(np.cos(a) * sign, 0.0)
            x += sign * 0.010 * thumb * np.sin(s * np.pi)
            if np.sin(a) > 0.0:
                z += bulge * (np.sin(a) ** 1.2)
            local = np.array([x, y, z, 1.0])
            p = g @ local
            # Normal from the squircle radial, ignoring the small bulge.
            nx, nz = squircle(a, 1.0, 1.0)
            n_local = _norm(np.array([nx, 0.15, nz]))
            n = g[:3, :3] @ n_local
            uv = np.array([0.5 + x * 6.0, 0.15 + s * 0.7])
            row.append(prim.add_vert(p[:3], n, uv, (wrist.index, 0, 0, 0), (1, 0, 0, 0)))
        rows.append(row)
    for ri in range(len(rows) - 1):
        for k in range(SIDES):
            k2 = (k + 1) % SIDES
            a, b = rows[ri][k], rows[ri][k2]
            c, d = rows[ri + 1][k2], rows[ri + 1][k]
            prim.tri(a, d, b)
            prim.tri(b, d, c)
    # Close the wrist end so the glove meets the cuff without a hole.
    center_l = np.array([0.0, 0.0, 0.0, 1.0])
    center = (g @ center_l)[:3]
    cap(prim, rows[0], center, g[:3, :3] @ np.array([0.0, -1.0, 0.0]), -1.0)


def bone_segment(prim: Prim, bone: Bone, length: float, r0: float, r1: float, overlap: float, flat: float):
    """Rigid glove segment. Local +Y is the finger, local +Z is the nail."""
    g = bone.global_matrix()
    rings = []
    steps = 5
    for i in range(steps):
        t = i / (steps - 1)
        y = -overlap + t * (length + overlap)
        # Pinch at the joint, fuller through the pad.
        pinch = 0.94 + 0.06 * np.sin(t * np.pi)
        if i == steps - 1:
            pinch = 0.88
        rx = (r0 + (r1 - r0) * t) * pinch
        rz = rx * flat
        center = g @ np.array([0.0, y, 0.0, 1.0])
        xa = g[:3, 0]
        za = g[:3, 2]
        rings.append((center[:3], xa, za, rx, rz))
    grid = loft(prim, rings, (bone.index, 0, 0, 0), (1, 0, 0, 0), 1.0, 1.0, 0.0)
    # Rounded tip on the last bone only (caller passes overlap and we cap the end).
    return grid


def cap_tip(prim: Prim, grid, bone: Bone):
    g = bone.global_matrix()
    end = grid[-1]
    # The loft's last ring is the tip ring. Pull a center out past it.
    center = g @ np.array([0.0, 0.012, 0.0, 1.0])
    # Find the y of the last ring from the first vertex.
    cap(prim, end, center[:3], g[:3, 1], 1.0)


def png_rgba(w: int, h: int, rgba: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    rows = []
    stride = w * 4
    for y in range(h):
        rows.append(b"\x00" + rgba[y * stride : (y + 1) * stride])
    raw = zlib.compress(b"".join(rows), 9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def tartan(size: int = 512) -> bytes:
    img = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            r, g, b = 168, 36, 32
            # Wide black sett so the plaid still reads when the sleeve is edge-on.
            if x % 48 < 8 or y % 48 < 8:
                r, g, b = 16, 14, 14
            if 8 <= (x % 48) <= 11 or 8 <= (y % 48) <= 11:
                r, g, b = 230, 214, 176
            if 22 <= (x % 48) <= 27 or 22 <= (y % 48) <= 27:
                r, g, b = 22, 64, 38
            if (x % 48) in (36, 37) or (y % 48) in (36, 37):
                r, g, b = 186, 140, 48
            if (x % 48) < 8 and (y % 48) < 8:
                r, g, b = 6, 6, 6
            i = (y * size + x) * 4
            img[i : i + 4] = bytes((r, g, b, 255))
    return png_rgba(size, size, bytes(img))


def leather(size: int = 256) -> bytes:
    rng = np.random.default_rng(7)
    noise = rng.integers(0, 18, size=(size, size), dtype=np.int32)
    img = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            n = int(noise[y, x]) - 8
            # Olive drab (#5a5a3a), with a little grain so the glove is not flat.
            r = 90 + n
            g = 90 + int(n * 0.85)
            b = 58 + int(n * 0.45)
            if y % 37 == 0:
                r, g, b = 62, 64, 40
            i = (y * size + x) * 4
            img[i : i + 4] = bytes((r, g, b, 255))
    return png_rgba(size, size, bytes(img))


FINGERS = {
    # Bases sit inside each other so a closed hand is one glove, not four spikes.
    "index": {"pos": np.array([0.014, PALM - 0.004, 0.004]), "dir": np.array([0.04, 0.99, 0.02]), "len": (0.040, 0.026, 0.020), "r": 0.0175},
    "middle": {"pos": np.array([0.004, PALM - 0.002, 0.005]), "dir": np.array([0.0, 1.0, 0.02]), "len": (0.044, 0.028, 0.022), "r": 0.0185},
    "ring": {"pos": np.array([-0.006, PALM - 0.004, 0.004]), "dir": np.array([-0.04, 0.99, 0.02]), "len": (0.040, 0.026, 0.020), "r": 0.0170},
    "pinky": {"pos": np.array([-0.015, PALM - 0.008, 0.002]), "dir": np.array([-0.08, 0.99, 0.01]), "len": (0.032, 0.022, 0.016), "r": 0.0155},
}


def add_hand_bones(parent_wrist: Bone, side: str, bones: list[Bone]):
    sign = 1.0 if side == "r" else -1.0
    z_hint = np.array([0.0, 0.15, 1.0])
    made = []
    for name, spec in FINGERS.items():
        pos = spec["pos"] * np.array([sign, 1.0, 1.0])
        direction = spec["dir"] * np.array([sign, 1.0, 1.0])
        prev = parent_wrist
        local_pos = pos
        for ji, length in enumerate(spec["len"]):
            rot = look_y(direction, z_hint) if ji == 0 else IDENT_Q
            # After the first joint the bone continues along its own +Y,
            # so the child origin is (0, length, 0) and rotation stays identity.
            if ji > 0:
                local_pos = np.array([0.0, spec["len"][ji - 1], 0.0])
                rot = IDENT_Q
            b = Bone(f"finger_{name}{ji + 1}.{side}", prev, local_pos, rot)
            bones.append(b)
            made.append((b, length, spec["r"] * (0.92 ** ji)))
            prev = b
    # Thumb: opposed, nail facing out and back.
    thumb_pos = np.array([0.028 * sign, 0.022, -0.008])
    thumb_dir = _norm(np.array([0.72 * sign, 0.48, -0.40]))
    nail = np.array([0.25 * sign, 0.35, 0.85])
    lengths = (0.032, 0.022, 0.016)
    radii = (0.016, 0.0145, 0.0125)
    prev = parent_wrist
    local_pos = thumb_pos
    for ji, length in enumerate(lengths):
        rot = look_y(thumb_dir, nail) if ji == 0 else IDENT_Q
        if ji > 0:
            local_pos = np.array([0.0, lengths[ji - 1], 0.0])
            rot = IDENT_Q
        b = Bone(f"finger_thumb{ji + 1}.{side}", prev, local_pos, rot)
        bones.append(b)
        made.append((b, length, radii[ji]))
        prev = b
    return made


def build_fingers(prim: Prim, segs: list[tuple]):
    for bone, length, radius in segs:
        # Last segment gets a tighter tip.
        r1 = radius * 0.78
        grid = bone_segment(prim, bone, length, radius, r1, length * 0.55, 0.90)
        if bone.name.startswith("finger_") and bone.name.split(".")[0].endswith("3"):
            cap_tip(prim, grid, bone)


def collect(root_bones: list[Bone]) -> list[Bone]:
    out = []

    def walk(b: Bone):
        b.index = len(out)
        out.append(b)
        for c in b.children:
            walk(c)

    for r in root_bones:
        walk(r)
    return out


def pad4(b: bytes) -> bytes:
    return b + b"\x00" * ((4 - len(b) % 4) % 4)


def pack_glb(sleeve: Prim, glove: Prim, bone_list: list[Bone], images: list[bytes]) -> bytes:
    # Buffer layout.
    blobs = []

    def push(arr: bytes) -> int:
        blobs.append(pad4(arr))
        return len(blobs) - 1

    def view_off(i: int) -> int:
        return sum(len(blobs[k]) for k in range(i))

    bufs = []
    # accessors filled after we know offsets
    accessors = []
    buffer_views = []

    def add_arr(data: bytes, count: int, ctype: str, component: int, target: int | None):
        idx = push(data)
        # placeholder, offset filled later
        buffer_views.append({"buffer": 0, "byteOffset": 0, "byteLength": len(data), "_idx": idx, **({"target": target} if target else {})})
        accessors.append({"bufferView": len(buffer_views) - 1, "byteOffset": 0, "componentType": component, "count": count, "type": ctype})
        return len(accessors) - 1

    def f32(a: np.ndarray) -> bytes:
        return np.ascontiguousarray(a, dtype=np.float32).tobytes()

    def prim_acc(prim: Prim):
        pos = np.stack(prim.pos)
        nrm = np.stack(prim.nrm)
        uv = np.stack(prim.uv)
        jn = np.array(prim.joints, dtype=np.uint16)
        wt = np.array(prim.weights, dtype=np.float32)
        ix = np.array(prim.idx, dtype=np.uint16)
        ids = {
            "POSITION": add_arr(f32(pos), len(pos), "VEC3", 5126, 34962),
            "NORMAL": add_arr(f32(nrm), len(nrm), "VEC3", 5126, 34962),
            "TEXCOORD_0": add_arr(f32(uv), len(uv), "VEC2", 5126, 34962),
            "JOINTS_0": add_arr(jn.tobytes(), len(jn), "VEC4", 5123, 34962),
            "WEIGHTS_0": add_arr(f32(wt), len(wt), "VEC4", 5126, 34962),
        }
        # min/max for position (required)
        accessors[ids["POSITION"]]["min"] = pos.min(axis=0).tolist()
        accessors[ids["POSITION"]]["max"] = pos.max(axis=0).tolist()
        indices = add_arr(ix.tobytes(), len(ix), "SCALAR", 5123, 34963)
        return ids, indices

    s_attr, s_idx = prim_acc(sleeve)
    g_attr, g_idx = prim_acc(glove)

    # glTF matrices are column-major. numpy stores row-major, so transpose each one.
    ibm_col = np.stack([np.linalg.inv(b.global_matrix()).T for b in bone_list]).astype(np.float32)
    ibm_acc = add_arr(np.ascontiguousarray(ibm_col).tobytes(), len(bone_list), "MAT4", 5126, None)

    img_views = []
    for blob in images:
        img_views.append(add_arr(blob, len(blob), "SCALAR", 5121, None))

    # Fix buffer view offsets now that blobs exist.
    blob = b"".join(blobs)
    for bv, acc in zip(buffer_views, accessors):
        bv["byteOffset"] = view_off(bv["_idx"])
        # byteLength stays the unpadded payload
        del bv["_idx"]

    # Image buffer views must not have a target.
    nodes = []
    # 0 root, 1 armature, then bones, then mesh
    nodes.append({"name": "FPArms", "children": [1, 2 + len(bone_list)]})
    bone_ids = list(range(2, 2 + len(bone_list)))
    root_ids = [2 + b.index for b in bone_list if b.parent is None]
    nodes.append({"name": "Armature", "children": root_ids})
    for b in bone_list:
        node = {
            "name": b.name,
            "translation": [float(x) for x in b.translation],
            "rotation": [float(x) for x in b.rotation],
        }
        kids = [2 + c.index for c in b.children]
        if kids:
            node["children"] = kids
        nodes.append(node)
    nodes.append({"name": "arms_mesh", "mesh": 0, "skin": 0})

    gltf = {
        "asset": {"version": "2.0", "generator": "farsigh-fp-arms"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "skins": [{"name": "Arms", "joints": bone_ids, "inverseBindMatrices": ibm_acc, "skeleton": 1}],
        "meshes": [{
            "name": "arms_mesh",
            "primitives": [
                {"attributes": s_attr, "indices": s_idx, "material": 0},
                {"attributes": g_attr, "indices": g_idx, "material": 1},
            ],
        }],
        "materials": [
            {
                "name": "flannel",
                "doubleSided": True,
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.86,
                },
            },
            {
                "name": "glove",
                "doubleSided": True,
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 1},
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.62,
                },
            },
        ],
        "textures": [
            {"sampler": 0, "source": 0},
            {"sampler": 0, "source": 1},
        ],
        "images": [
            {"bufferView": accessors[i]["bufferView"], "mimeType": "image/png"} for i in img_views
        ],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(blob)}],
    }
    # Drop empty target-less issues: images use SCALAR accessors which is a bit
    # non-standard but widely accepted. Godot wants image bufferViews.
    text = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    text = pad4(text)
    blob = pad4(blob)
    total = 12 + 8 + len(text) + 8 + len(blob)
    header = struct.pack("<III", 0x46546C67, 2, total)
    chunk_json = struct.pack("<I", len(text)) + b"JSON" + text
    chunk_bin = struct.pack("<I", len(blob)) + b"BIN\x00" + blob
    return header + chunk_json + chunk_bin


def main():
    bones: list[Bone] = []
    roots = []
    for side, _sign in (("r", 1.0), ("l", -1.0)):
        bicep = Bone(f"bicep.{side}", None, np.zeros(3), IDENT_Q)
        fore = Bone(f"forearm.{side}", bicep, np.array([0.0, UPPER, 0.0]), IDENT_Q)
        wrist = Bone(f"wrist.{side}", fore, np.array([0.0, FORE, 0.0]), IDENT_Q)
        bones.extend([bicep, fore, wrist])
        roots.append(bicep)
    # Finger bones are parented inside add_hand_bones; collect walks from roots.
    # add_hand_bones appends into `bones` but children are linked via parent.
    segs = []
    by_name = {}
    # Wrist objects are already created. Find them after we have the list... they
    # are in `bones` but fingers not yet. Grab wrist refs from the chain.
    wrists = {b.name.split(".")[1]: b for b in bones if b.name.startswith("wrist.")}
    finger_segs = []
    for side in ("r", "l"):
        finger_segs.extend(add_hand_bones(wrists[side], side, bones))
    ordered = collect(roots)
    by_name = {b.name: b for b in ordered}

    # Sanity: bone +Y matches the authored direction.
    q = look_y(np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0]))
    got = quat_rotate(q, np.array([0.0, 1.0, 0.0]))
    assert np.allclose(got, [0, 1, 0], atol=1e-5), got

    sleeve = Prim()
    glove = Prim()
    for side in ("r", "l"):
        build_sleeve(sleeve, by_name, side)
        build_palm(glove, by_name[f"wrist.{side}"], side)
    build_fingers(glove, finger_segs)

    # Re-index happened before finger bones were... wait, add_hand_bones runs
    # BEFORE collect, and collect assigns indices. finger_segs hold Bone objects
    # whose .index is set by collect. Good.
    # But build_sleeve uses by_name indices. Those are set. Good.

    data = pack_glb(sleeve, glove, ordered, [tartan(), leather()])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(data)
    print(f"wrote {OUT} ({len(data)} bytes), bones={len(ordered)}, sleeve_tris={len(sleeve.idx)//3}, glove_tris={len(glove.idx)//3}")
    for b in ordered:
        if b.name in ("bicep.r", "forearm.r", "wrist.r", "finger_index1.r", "finger_thumb1.r"):
            g = b.global_matrix()
            print(f"  {b.name:20} origin {g[:3,3].round(4)}  Y {g[:3,1].round(3)}")


if __name__ == "__main__":
    main()
