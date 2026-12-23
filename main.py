#!/usr/bin/env python3
"""Caught red-pawed: a guilty dog beside the ruined Christmas dinner.

Pure-stdlib deterministic renderer. Draws the whole scene with analytic
shapes on a 2x supersampled buffer, box-downsamples to 1024x1024 and
writes entry.png (zlib/struct PNG, no third-party code).
"""
import math
import os
import random
import struct
import zlib

W = H = 1024
SS = 2
SW = W * SS
SH = H * SS

# RGB framebuffer at supersampled resolution.
buf = bytearray(SW * SH * 3)


def clamp(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)


def lerp_c(a, b, t):
    return (a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t)


def put_span(y, x0, x1, col, alpha=1.0):
    """Fill one supersampled scanline span [x0, x1] on row y."""
    if y < 0 or y >= SH:
        return
    x0 = max(0, x0)
    x1 = min(SW - 1, x1)
    if x1 < x0:
        return
    r, g, b = clamp(col[0]), clamp(col[1]), clamp(col[2])
    base = (y * SW + x0) * 3
    n = x1 - x0 + 1
    if alpha >= 0.999:
        buf[base:base + n * 3] = bytes((r, g, b)) * n
    else:
        ia = 1.0 - alpha
        for i in range(base, base + n * 3, 3):
            buf[i] = clamp(buf[i] * ia + r * alpha)
            buf[i + 1] = clamp(buf[i + 1] * ia + g * alpha)
            buf[i + 2] = clamp(buf[i + 2] * ia + b * alpha)


def rect(x0, y0, x1, y1, top, bottom=None, alpha=1.0):
    if bottom is None:
        bottom = top
    ya, yb = int(y0 * SS), int(y1 * SS)
    for y in range(ya, yb + 1):
        t = (y - ya) / max(1, yb - ya)
        put_span(y, int(x0 * SS), int(x1 * SS), lerp_c(top, bottom, t), alpha)


def ellipse(cx, cy, rx, ry, top, bottom=None, alpha=1.0):
    if bottom is None:
        bottom = top
    ya, yb = int((cy - ry) * SS), int((cy + ry) * SS)
    for y in range(ya, yb + 1):
        v = (y / SS - cy) / ry
        if v < -1.0 or v > 1.0:
            continue
        half = rx * math.sqrt(max(0.0, 1.0 - v * v))
        t = (v + 1.0) / 2.0
        put_span(y, int((cx - half) * SS), int((cx + half) * SS),
                 lerp_c(top, bottom, t), alpha)


def rot_ellipse(cx, cy, rx, ry, ang, top, bottom=None, alpha=1.0):
    if bottom is None:
        bottom = top
    ca, sa = math.cos(ang), math.sin(ang)
    ext = math.sqrt(rx * rx + ry * ry)
    ya, yb = int((cy - ext) * SS), int((cy + ext) * SS)
    xa, xb = int((cx - ext) * SS), int((cx + ext) * SS)
    for y in range(ya, yb + 1):
        py = y / SS - cy
        t = (py / ext + 1.0) / 2.0
        col = lerp_c(top, bottom, max(0.0, min(1.0, t)))
        run = None
        for x in range(xa, xb + 2):
            inside = False
            if x <= xb:
                px = x / SS - cx
                u = (px * ca + py * sa) / rx
                v = (-px * sa + py * ca) / ry
                inside = u * u + v * v <= 1.0
            if inside and run is None:
                run = x
            elif not inside and run is not None:
                put_span(y, run, x - 1, col, alpha)
                run = None


def polygon(pts, top, bottom=None, alpha=1.0):
    if bottom is None:
        bottom = top
    ys = [p[1] for p in pts]
    ya, yb = int(min(ys) * SS), int(max(ys) * SS)
    n = len(pts)
    for y in range(ya, yb + 1):
        py = y / SS
        nodes = []
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 <= py < y2) or (y2 <= py < y1):
                nodes.append(x1 + (py - y1) / (y2 - y1) * (x2 - x1))
        nodes.sort()
        t = (py - min(ys)) / max(1.0, max(ys) - min(ys))
        col = lerp_c(top, bottom, t)
        for i in range(0, len(nodes) - 1, 2):
            put_span(y, int(nodes[i] * SS), int(nodes[i + 1] * SS), col, alpha)


def capsule(x1, y1, x2, y2, width, col, alpha=1.0):
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length * width / 2.0, dx / length * width / 2.0
    polygon([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
             (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], col, col, alpha)
    ellipse(x1, y1, width / 2.0, width / 2.0, col, col, alpha)
    ellipse(x2, y2, width / 2.0, width / 2.0, col, col, alpha)


def polyline(pts, width, col, alpha=1.0):
    for i in range(len(pts) - 1):
        capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                width, col, alpha)


def outline_ellipse(cx, cy, rx, ry, width, col, alpha=1.0):
    steps = 90
    pts = [(cx + rx * math.cos(i / steps * 2 * math.pi),
            cy + ry * math.sin(i / steps * 2 * math.pi))
           for i in range(steps + 1)]
    polyline(pts, width, col, alpha)


INK = (58, 32, 22)


def paw_print(cx, cy, s, ang, col, alpha=0.9):
    """One gravy paw print: main pad plus four toe beans, rotated."""
    ca, sa = math.cos(ang), math.sin(ang)

    def place(dx, dy, rx, ry):
        rot_ellipse(cx + dx * ca - dy * sa, cy + dx * sa + dy * ca,
                    rx, ry, ang, col, col, alpha)
    place(0, s * 0.25, s * 0.55, s * 0.42)
    for dx, dy in ((-0.62, -0.42), (-0.22, -0.66), (0.22, -0.66), (0.62, -0.42)):
        place(dx * s, dy * s, s * 0.20, s * 0.27)


# ---------------------------------------------------------------- scene
rng = random.Random(20261223)

# Wall: warm cream into deep evening teal at the edges, floor below.
rect(0, 0, 1024, 700, (246, 220, 178), (196, 138, 96))
rect(0, 700, 1024, 1024, (146, 92, 56), (92, 54, 34))
for i in range(9):  # floor planks, perspective-ish
    y = 716 + i * 38
    rect(0, y, 1024, y + 3, (70, 40, 26), (70, 40, 26), 0.55)
for i in range(-4, 14):
    capsule(512 + i * 46, 700, 512 + i * 118, 1024, 3, (70, 40, 26), 0.4)
# Vignette corners.
for cx, cy in ((0, 0), (1024, 0), (0, 1024), (1024, 1024)):
    ellipse(cx, cy, 430, 430, (40, 22, 30), (40, 22, 30), 0.16)

# Window right: snowy night, warm frame, moon.
rect(768, 84, 986, 392, (96, 58, 34), (70, 40, 24))
rect(784, 100, 970, 376, (28, 44, 86), (64, 92, 138))
ellipse(912, 158, 34, 34, (250, 240, 200), (226, 208, 160))
ellipse(898, 148, 30, 30, (34, 52, 96), (34, 52, 96), 0.85)
for _ in range(90):
    x = rng.uniform(792, 962)
    y = rng.uniform(108, 368)
    r = rng.uniform(1.6, 4.2)
    ellipse(x, y, r, r, (245, 248, 255), (245, 248, 255), 0.9)
polygon([(784, 330), (860, 292), (930, 326), (970, 306), (970, 376),
         (784, 376)], (232, 240, 250), (196, 212, 236))
rect(868, 100, 884, 376, (96, 58, 34), (70, 40, 24))
rect(784, 228, 970, 244, (96, 58, 34), (70, 40, 24))

# Garland + string lights across the top.
garland = [(x, 26 + 34 * math.sin(x / 1024 * math.pi * 3)) for x in range(0, 1025, 32)]
polyline(garland, 15, (34, 92, 52))
polyline([(x, y - 4) for x, y in garland], 6, (58, 132, 74))
bulb_cols = [(255, 84, 70), (255, 196, 64), (84, 200, 255), (120, 255, 140),
             (255, 130, 210)]
for i, (x, y) in enumerate(garland[1:-1]):
    c = bulb_cols[i % len(bulb_cols)]
    ellipse(x, y + 16, 17, 17, c, c, 0.28)
    ellipse(x, y + 16, 7, 9, c, c)

# Christmas tree, left behind the table.
rect(128, 560, 168, 680, (96, 58, 34), (66, 38, 22))
for tier, (ty, tw) in enumerate(((120, 92), (240, 140), (370, 185), (500, 228))):
    polygon([(148, ty), (148 - tw, ty + 190), (148 + tw, ty + 190)],
            (44, 128, 70), (22, 78, 44))
    for _ in range(26):
        t = rng.random()
        x = 148 + rng.uniform(-tw, tw) * t
        y = ty + 16 + t * 168
        capsule(x, y, x + rng.uniform(-14, 14), y + rng.uniform(8, 20),
                4, (70, 164, 92), 0.7)
# Star.
star = []
for i in range(10):
    a = -math.pi / 2 + i * math.pi / 5
    r = 38 if i % 2 == 0 else 16
    star.append((148 + r * math.cos(a), 104 + r * math.sin(a)))
polygon(star, (255, 214, 84), (232, 168, 40))
ellipse(148, 104, 52, 52, (255, 220, 120), (255, 220, 120), 0.25)
# Baubles + lights on the tree.
for _ in range(46):
    t = rng.random()
    y = 170 + t * 500
    half = 60 + t * 160
    x = 148 + rng.uniform(-half, half)
    c = bulb_cols[rng.randrange(len(bulb_cols))]
    ellipse(x, y, 13, 13, c, c, 0.30)
    ellipse(x, y, 7.5, 7.5, tuple(min(255, v + 40) for v in c), c)
    ellipse(x - 2.5, y - 2.5, 2.4, 2.4, (255, 255, 255), (255, 255, 255), 0.9)
# Presents under the tree.
for x, y, w, h, c, rib in ((36, 648, 96, 64, (196, 44, 52), (255, 214, 84)),
                           (196, 664, 84, 52, (44, 104, 190), (255, 255, 255)),
                           (96, 700, 70, 44, (44, 150, 92), (255, 120, 120))):
    rect(x, y, x + w, y + h, tuple(min(255, v + 34) for v in c), c)
    rect(x + w / 2 - 6, y, x + w / 2 + 6, y + h, rib, rib)
    rect(x, y + h / 2 - 5, x + w, y + h / 2 + 5, rib, rib)

# Framed picture on the wall, knocked crooked, gravy paw on the glass.
polygon([(596, 120), (716, 96), (736, 216), (616, 240)], (110, 70, 38),
        (76, 46, 24))
polygon([(610, 132), (704, 112), (720, 204), (626, 224)], (168, 206, 226),
        (110, 150, 196))
ellipse(664, 162, 26, 26, (255, 226, 140), (255, 226, 140))
polygon([(610, 224), (660, 176), (700, 210), (720, 196), (720, 204),
         (626, 224)], (74, 140, 84), (44, 100, 58))
paw_print(688, 150, 17, 0.5, (122, 72, 30), 0.85)

# ---------------------------------------------------------------- dog body
# Tail wagging behind, left side, with a bauble stuck on it.
polyline([(300, 640), (196, 660), (140, 596)], 44, (150, 96, 52))
polyline([(300, 632), (200, 648), (148, 592)], 18, (186, 130, 76))
ellipse(140, 592, 15, 15, (255, 84, 70), (196, 44, 52))
ellipse(135, 587, 4.5, 4.5, (255, 255, 255), (255, 255, 255), 0.9)

# Body (behind the table), chest bib napkin.
ellipse(470, 640, 215, 205, (196, 138, 82), (140, 90, 48))
ellipse(470, 660, 150, 165, (238, 210, 168), (206, 168, 118))
# Napkin bib tucked at the neck, gravy-stained, big paw print on it.
polygon([(392, 512), (548, 512), (586, 668), (354, 668)],
        (252, 250, 244), (224, 216, 198))
polygon([(392, 512), (548, 512), (556, 548), (384, 548)],
        (226, 220, 204), (210, 202, 186))
paw_print(464, 622, 30, -0.15, (122, 72, 30), 0.92)
ellipse(420, 560, 26, 13, (146, 92, 44), (146, 92, 44), 0.55)
ellipse(528, 642, 20, 10, (146, 92, 44), (146, 92, 44), 0.5)

# Raised left arm (viewer left) swearing innocence -- holding the drumstick.
# Kept well clear of the ear so the paw and drumstick read at a glance.
capsule(330, 590, 168, 486, 76, (178, 120, 68))
capsule(322, 576, 178, 482, 36, (206, 152, 92))
# Drumstick in that paw: bone up, meat down in the grip.
capsule(138, 462, 96, 356, 21, (250, 244, 226))
ellipse(88, 344, 21, 21, (252, 248, 234), (232, 222, 200))
ellipse(117, 336, 20, 20, (252, 248, 234), (232, 222, 200))
rot_ellipse(156, 458, 64, 86, 0.5, (212, 120, 58), (146, 70, 32))
rot_ellipse(137, 428, 35, 54, 0.5, (238, 160, 90), (238, 160, 90), 0.8)
ellipse(184, 510, 9, 17, (122, 72, 30), (122, 72, 30), 0.85)  # gravy drip
# Paw gripping it, toes wrapped round.
ellipse(162, 486, 48, 42, (220, 168, 106), (172, 116, 64))
for dx in (-32, -11, 12, 34):
    ellipse(162 + dx, 458, 14, 18, (234, 186, 124), (186, 132, 76))
    capsule(162 + dx, 448, 162 + dx, 465, 4, INK, 0.55)

# Right arm reaching onto the table, paw planted in the gravy pool.
capsule(606, 590, 668, 668, 72, (178, 120, 68))
capsule(600, 578, 656, 656, 32, (206, 152, 92))

# ---------------------------------------------------------------- head
# Ears first (behind head): left drooping, right flipped inside-out.
rot_ellipse(292, 372, 72, 150, 0.34, (122, 74, 40), (82, 48, 26))
rot_ellipse(300, 386, 42, 112, 0.34, (164, 104, 58), (116, 70, 38))
rot_ellipse(652, 330, 66, 128, -0.72, (122, 74, 40), (82, 48, 26))
rot_ellipse(660, 318, 38, 92, -0.72, (226, 164, 140), (196, 128, 104))
# Head.
ellipse(472, 368, 196, 182, (214, 156, 94), (162, 106, 58))
ellipse(430, 300, 150, 120, (232, 182, 120), (232, 182, 120), 0.55)
# Forehead patch.
rot_ellipse(540, 252, 66, 44, 0.4, (150, 96, 52), (150, 96, 52), 0.8)
# Fur strokes on head and ears.
for _ in range(420):
    a = rng.uniform(0, 2 * math.pi)
    rr = math.sqrt(rng.random()) * 0.94
    x = 472 + math.cos(a) * rr * 188
    y = 368 + math.sin(a) * rr * 174
    if y > 420 and abs(x - 472) < 118:
        continue  # keep the muzzle clean
    c = (238, 196, 138) if rng.random() < 0.5 else (150, 98, 54)
    capsule(x, y, x + rng.uniform(-6, 6), y + rng.uniform(10, 22), 3.4, c, 0.5)
for _ in range(160):
    a = rng.uniform(0, 2 * math.pi)
    rr = math.sqrt(rng.random()) * 0.9
    x = 470 + math.cos(a) * rr * 200
    y = 650 + math.sin(a) * rr * 190
    if abs(x - 470) < 120 and y < 680:
        continue
    c = (226, 178, 118) if rng.random() < 0.5 else (140, 90, 48)
    capsule(x, y, x + rng.uniform(-6, 6), y + rng.uniform(10, 20), 3.4, c, 0.45)

# Santa hat, knocked sideways, gravy paw print on the pompom.
polygon([(330, 238), (470, 128), (560, 96), (612, 150), (540, 196),
         (452, 262)], (216, 48, 56), (156, 28, 38))
polygon([(356, 232), (478, 140), (540, 116), (500, 176), (430, 244)],
        (238, 84, 88), (238, 84, 88), 0.8)
rot_ellipse(458, 244, 150, 40, -0.16, (252, 250, 246), (222, 216, 202))
for _ in range(60):
    x = rng.uniform(322, 596)
    y = 244 - (x - 458) * 0.16 + rng.uniform(-30, 30)
    ellipse(x, y, rng.uniform(8, 16), rng.uniform(7, 13),
            (255, 255, 255), (255, 255, 255), 0.5)
ellipse(612, 158, 40, 40, (252, 250, 246), (216, 208, 192))
paw_print(612, 158, 19, 0.4, (122, 72, 30), 0.9)

# Eyes: huge, pupils slid hard right toward the turkey (side-eye).
for ex in (396, 548):
    ellipse(ex, 356, 52, 58, (255, 255, 255), (232, 226, 216))
    outline_ellipse(ex, 356, 52, 58, 5, INK, 0.75)
    ellipse(ex + 29, 342, 22, 25, (46, 28, 20), (20, 12, 10))
    ellipse(ex + 37, 331, 7.5, 7.5, (255, 255, 255), (255, 255, 255))
    ellipse(ex + 20, 353, 3.4, 3.4, (255, 255, 255), (255, 255, 255), 0.85)
    # Slight upper lid: trying very hard to look casual, not sleepy.
    rot_ellipse(ex, 306, 54, 15, 0.06, (186, 128, 74), (186, 128, 74), 0.95)
# Raised, uneven guilty brows.
polyline([(344, 282), (392, 262), (446, 278)], 13, (96, 58, 32))
polyline([(500, 268), (552, 244), (604, 262)], 13, (96, 58, 32))
# Worry wrinkles between the brows.
for dx in (-14, 0, 14):
    capsule(472 + dx, 282, 472 + dx, 306, 5, (140, 92, 50), 0.8)

# Muzzle, nose, tight wavy mouth, gravy beard.
ellipse(472, 472, 126, 88, (246, 226, 190), (222, 192, 146))
ellipse(472, 430, 52, 36, (52, 34, 34), (24, 16, 18))
ellipse(454, 418, 16, 10, (255, 255, 255), (255, 255, 255), 0.75)
capsule(472, 462, 472, 492, 6, INK, 0.8)
wavy = [(406 + i * 13, 510 + (5 if i % 2 else -5)) for i in range(11)]
polyline(wavy, 6, INK, 0.9)
# One guilty tooth poking out.
polygon([(516, 520), (540, 518), (528, 548)], (255, 255, 250),
        (232, 228, 214))
# Gravy smeared round the mouth and dripping off the chin.
ellipse(408, 500, 34, 18, (146, 92, 44), (146, 92, 44), 0.75)
ellipse(548, 494, 28, 15, (146, 92, 44), (146, 92, 44), 0.7)
for x, ln in ((436, 26), (472, 38), (508, 22)):
    capsule(x, 526, x, 526 + ln, 11, (138, 84, 38), 0.92)
    ellipse(x, 531 + ln, 8.5, 11, (138, 84, 38), (138, 84, 38), 0.92)
# A pea stuck to the cheek. Evidence.
ellipse(606, 452, 13, 13, (96, 196, 84), (52, 140, 54))
ellipse(602, 447, 4, 4, (220, 255, 210), (220, 255, 210), 0.9)
# Cranberry splat on the forehead.
ellipse(366, 300, 15, 11, (196, 36, 54), (196, 36, 54), 0.9)
ellipse(388, 316, 7, 6, (196, 36, 54), (196, 36, 54), 0.9)

# ---------------------------------------------------------------- table
# Tablecloth, dragged askew, front hanging edge.
polygon([(28, 664), (996, 640), (1024, 800), (0, 824)],
        (250, 246, 236), (216, 206, 188))
polygon([(0, 824), (1024, 800), (1024, 856), (0, 880)],
        (238, 230, 214), (198, 186, 164))
# Red check stripes, skewed with the cloth.
for i in range(9):
    x = 60 + i * 116
    polyline([(x, 660), (x + 26, 880)], 13, (208, 64, 64), 0.5)
polyline([(0, 736), (1024, 714)], 13, (208, 64, 64), 0.45)
polyline([(0, 842), (1024, 820)], 13, (208, 64, 64), 0.45)
# Cloth corner yanked down on the right, dragging a plate with it.
polygon([(880, 652), (1024, 800), (1024, 856), (946, 856), (906, 740)],
        (244, 238, 224), (204, 192, 170))
# Table legs peeking below.
rect(70, 856, 112, 990, (96, 58, 34), (64, 38, 22))
rect(912, 836, 954, 972, (96, 58, 34), (64, 38, 22))

# Gravy puddles spreading from the tipped boat to the dog's planted paw:
# separate glossy pools so the cloth and the wreckage stay readable.
ellipse(308, 700, 108, 21, (150, 94, 46), (122, 72, 30), 0.92)
ellipse(508, 730, 92, 17, (158, 102, 52), (128, 78, 34), 0.92)
ellipse(652, 704, 82, 19, (158, 102, 52), (128, 78, 34), 0.92)
ellipse(308, 695, 66, 11, (190, 134, 76), (190, 134, 76), 0.55)
ellipse(512, 725, 54, 9, (190, 134, 76), (190, 134, 76), 0.5)
# Thin gravy drip off the front edge.
capsule(548, 748, 546, 848, 15, (140, 86, 40), 0.92)
ellipse(546, 858, 34, 11, (140, 86, 40), (140, 86, 40), 0.92)

# Tipped gravy boat, left.
rot_ellipse(196, 664, 86, 40, -0.5, (252, 252, 250), (210, 208, 200))
rot_ellipse(196, 658, 66, 27, -0.5, (146, 92, 44), (122, 72, 30))
polyline([(262, 626), (308, 606), (322, 636)], 12, (240, 240, 236))
ellipse(150, 700, 12, 18, (138, 84, 38), (138, 84, 38), 0.9)

# The turkey: platter tilted, carcass picked nearly bare, ribs showing.
ellipse(806, 714, 168, 46, (206, 212, 220), (150, 158, 172))
ellipse(806, 704, 146, 38, (238, 242, 248), (196, 204, 216))
rot_ellipse(800, 652, 118, 74, -0.12, (198, 118, 58), (138, 72, 34))
rot_ellipse(776, 628, 78, 44, -0.12, (226, 152, 86), (226, 152, 86), 0.8)
# Bare ribcage arcs where the meat used to be.
for i in range(5):
    x = 738 + i * 30
    rib = [(x + 16 * math.sin(t * math.pi), 610 + t * 82)
           for t in (0.0, 0.25, 0.5, 0.75, 1.0)]
    polyline(rib, 8, (248, 240, 222))
# Remaining drumstick, gnawed, bone bare.
capsule(884, 640, 946, 584, 18, (250, 244, 226))
ellipse(954, 574, 17, 17, (252, 248, 234), (232, 222, 200))
ellipse(928, 566, 16, 16, (252, 248, 234), (232, 222, 200))
rot_ellipse(866, 656, 44, 58, -0.7, (190, 104, 50), (132, 64, 30))
# Cranberry sauce splattered round the platter.
for x, y, r in ((664, 730, 18), (700, 752, 12), (930, 738, 16), (884, 760, 10),
                (640, 700, 9)):
    ellipse(x, y, r, r * 0.55, (196, 36, 54), (150, 24, 42), 0.92)

# Toppled plate stack + one plate sliding off the right edge.
for i, (x, y, a) in enumerate(((120, 756, 0.2), (168, 776, -0.15),
                               (96, 792, 0.35))):
    rot_ellipse(x, y, 72, 22, a, (252, 252, 250), (204, 202, 196))
    rot_ellipse(x, y - 3, 52, 15, a, (228, 230, 234), (228, 230, 234))
rot_ellipse(968, 806, 66, 20, 0.85, (252, 252, 250), (204, 202, 196))
# Broken plate shards on the floor.
for pts in (((820, 936), (884, 920), (876, 956), (826, 958)),
            ((742, 962), (796, 950), (800, 980), (748, 984)),
            ((896, 966), (940, 958), (936, 986), (900, 988))):
    polygon(list(pts), (250, 250, 248), (206, 206, 202))

# Fallen candle, still lit, wax pooling; knocked wine glass, red spill.
capsule(330, 742, 428, 722, 26, (250, 246, 236))
ellipse(446, 716, 13, 20, (255, 176, 64), (255, 120, 40))
ellipse(446, 722, 6, 10, (255, 238, 170), (255, 238, 170))
ellipse(446, 714, 40, 40, (255, 190, 90), (255, 190, 90), 0.28)
ellipse(392, 750, 58, 13, (244, 238, 224), (244, 238, 224), 0.9)
ellipse(614, 756, 84, 20, (150, 28, 48), (116, 18, 38), 0.9)
polyline([(640, 738), (700, 714)], 7, (220, 232, 240), 0.9)
ellipse(716, 708, 30, 16, (220, 232, 240), (220, 232, 240), 0.45)
outline_ellipse(716, 708, 30, 16, 4, (240, 248, 252), 0.9)

# Peas and sprouts everywhere: table, floor, one on the bib.
pea_spots = [(300, 688), (356, 716), (520, 730), (586, 700), (700, 664),
             (210, 756), (470, 762), (760, 786), (150, 820), (640, 820),
             (120, 910), (300, 946), (470, 916), (620, 958), (240, 986),
             (700, 900), (90, 968), (540, 990), (380, 872), (830, 872)]
for x, y in pea_spots:
    ellipse(x, y, 11, 11, (104, 204, 92), (56, 148, 58))
    ellipse(x - 3.5, y - 3.5, 3.4, 3.4, (226, 255, 214), (226, 255, 214), 0.9)
ellipse(542, 588, 12, 12, (104, 204, 92), (56, 148, 58))

# Overturned chair, foreground right, legs in the air.
polygon([(806, 880), (972, 852), (986, 896), (820, 926)],
        (140, 88, 50), (102, 62, 34))
for x1, y1, x2, y2 in ((826, 884, 786, 792), (958, 860, 946, 764),
                       (846, 918, 820, 1000), (972, 892, 990, 978)):
    capsule(x1, y1, x2, y2, 20, (122, 76, 44))
capsule(786, 792, 946, 764, 16, (122, 76, 44))
capsule(820, 1000, 990, 978, 16, (122, 76, 44))
# Tinsel tangled round the chair legs.
for i in range(7):
    x = 800 + i * 24
    capsule(x, 800 - i * 4, x + 16, 836 - i * 4, 6,
            (255, 214, 84) if i % 2 else (255, 120, 160), 0.95)

# THE WORLD RULE: gravy paw prints absolutely everywhere.
paw_print(286, 776, 23, 0.9, (122, 72, 30), 0.92)   # across the cloth front
paw_print(424, 796, 23, 1.2, (122, 72, 30), 0.92)
paw_print(646, 788, 23, 1.5, (122, 72, 30), 0.92)
paw_print(210, 920, 27, 0.4, (186, 128, 70), 0.95)  # floor trail, glossy
paw_print(330, 962, 27, 0.15, (186, 128, 70), 0.95)
paw_print(462, 930, 27, -0.2, (186, 128, 70), 0.95)
paw_print(96, 850, 22, 0.8, (186, 128, 70), 0.9)
paw_print(752, 492, 21, 0.3, (122, 72, 30), 0.85)   # on the wall
paw_print(862, 906, 20, -0.6, (186, 128, 70), 0.9)  # on the chair seat

# Dog's planted paw on the table, toes splayed in the gravy.
ellipse(648, 700, 56, 36, (220, 168, 106), (172, 116, 64))
for dx, dy in ((-44, 15), (-15, 26), (15, 26), (44, 15)):
    ellipse(648 + dx, 700 + dy, 16, 14, (234, 186, 124), (186, 132, 76))
    capsule(648 + dx, 700 + dy - 9, 648 + dx, 700 + dy + 4, 4, INK, 0.5)
ellipse(648, 720, 44, 12, (138, 84, 38), (138, 84, 38), 0.55)
# Fork stuck upright in the table beside the paw, bent.
polyline([(596, 726), (588, 656)], 7, (170, 178, 192))
for dx in (-9, 0, 9):
    capsule(588 + dx, 656, 584 + dx, 630, 5, (170, 178, 192))

# Speech bubble: the whole defence.
ellipse(792, 116, 182, 62, (255, 255, 255), (240, 238, 232))
polygon([(664, 148), (606, 228), (714, 166)], (255, 255, 255),
        (255, 255, 255))
outline_ellipse(792, 116, 182, 62, 5, INK, 0.8)

FONT = {
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "'": ("00100", "00100", "01000", "00000", "00000", "00000", "00000"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    " ": ("00000",) * 7,
}
text = "WASN'T ME."
scale = 5
tw = len(text) * 6 * scale - scale
tx = 792 - tw / 2
ty = 116 - 7 * scale / 2
for ci, ch in enumerate(text):
    glyph = FONT[ch]
    for row in range(7):
        for col in range(5):
            if glyph[row][col] == "1":
                x = tx + ci * 6 * scale + col * scale
                y = ty + row * scale
                rect(x, y, x + scale - 1, y + scale - 1, INK, INK)

# Warm glow from the tree lights over the whole scene.
ellipse(200, 420, 330, 330, (255, 196, 110), (255, 196, 110), 0.10)
ellipse(512, 470, 560, 420, (255, 220, 160), (255, 220, 160), 0.07)


# ---------------------------------------------------------------- output
def downsample():
    out = bytearray(W * H * 3)
    for y in range(H):
        r0 = (2 * y) * SW * 3
        r1 = (2 * y + 1) * SW * 3
        o = y * W * 3
        for x in range(W):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            out[o] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3] + 2) >> 2
            out[o + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] +
                          buf[i1 + 4] + 2) >> 2
            out[o + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] +
                          buf[i1 + 5] + 2) >> 2
            o += 3
    return out


def chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data +
            struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def write_png(path, pixels):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        row = pixels[y * stride:(y + 1) * stride]
        raw.append(1)  # Sub filter: flat areas compress hard
        prev = (0, 0, 0)
        for i in range(0, stride, 3):
            raw.append((row[i] - prev[0]) & 0xFF)
            raw.append((row[i + 1] - prev[1]) & 0xFF)
            raw.append((row[i + 2] - prev[2]) & 0xFF)
            prev = (row[i], row[i + 1], row[i + 2])
    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), downsample())


if __name__ == "__main__":
    main()
