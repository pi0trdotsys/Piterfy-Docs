#!/usr/bin/env python3
"""Generuje logo Piterfy jako PNG (avatar konta wysyłającego maile).

Logo Piterfy (zgodne z UI / piterfy.js): zielone kółko #1db954 z czterema
czarnymi słupkami korektora (stroke-linecap round). Czysty stdlib (bez PIL).
"""
import struct
import zlib

W = H = 512
SCALE = 16                       # logo 30x30 -> 480x480
OFFSET = (512 - 30 * SCALE) // 2  # wyśrodkowanie w 512

GREEN = (29, 185, 84, 255)       # #1db954
BLACK = (0, 0, 0, 255)

CX = CY = 256
R = 240

# Słupki z piterfy.js (stroke-linecap round):
#   M9 19 v-6   -> x=9,  y 13..19 (h=6)
#   M13 21 V9   -> x=13, y  9..21 (h=12)
#   M17 18 v-7  -> x=17, y 11..18 (h=7)
#   M21 16 v-3  -> x=21, y 13..16 (h=3)
BARS = [(9, 13, 19), (13, 9, 21), (17, 11, 18), (21, 13, 16)]
STROKE = 2.4


def in_capsule(px, py, cx, y0, y1, hw):
    seg_top = y0 + hw
    seg_bot = y1 - hw
    if py < seg_top:
        return (px - cx) ** 2 + (py - seg_top) ** 2 <= hw * hw
    if py > seg_bot:
        return (px - cx) ** 2 + (py - seg_bot) ** 2 <= hw * hw
    return abs(px - cx) <= hw


def chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


rows = []
for y in range(H):
    row = bytearray([0])  # filtr 0
    for x in range(W):
        if (x - CX) ** 2 + (y - CY) ** 2 > R * R:
            row += b"\x00\x00\x00\x00"  # przezroczyste tło
            continue
        color = GREEN
        hw = STROKE * SCALE / 2
        for bx, y0, y1 in BARS:
            cx = OFFSET + bx * SCALE
            ty0 = OFFSET + y0 * SCALE
            ty1 = OFFSET + y1 * SCALE
            if in_capsule(x, y, cx, ty0, ty1, hw):
                color = BLACK
                break
        row += bytes(color)
    rows.append(bytes(row))

png = b"\x89PNG\r\n\x1a\n"
png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 6, 0, 0, 0))
png += chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
png += chunk(b"IEND", b"")

out = "/home/user/piterfy-stack/ops/piterfy-logo.png"
with open(out, "wb") as fh:
    fh.write(png)
print(f"OK: {out} ({len(png)} bajtów)")

