#!/usr/bin/env python3
"""The Fridge at 3 A.M. -- a banana limbo contest on the middle shelf.

Pure standard library. Draws one 1024x1024 PNG with a small supersampled
rasteriser (shapes are rendered at 2x and box-downsampled for smooth edges).
No text: the joke is a banana leaning back under a celery stalk held by two
bottles while the shelf below cheers, lit by the fridge bulb.
"""
import math
import os
import struct
import zlib

W = H = 1024
SS = 2
CW, CH = W * SS, H * SS
buf = bytearray(CW * CH * 3)


def blend_px(x, y, color, alpha):
    if 0 <= x < CW and 0 <= y < CH:
        i = (y * CW + x) * 3
        if alpha >= 1.0:
            buf[i], buf[i + 1], buf[i + 2] = color
        else:
            inv = 1.0 - alpha
            buf[i] = int(buf[i] * inv + color[0] * alpha)
            buf[i + 1] = int(buf[i + 1] * inv + color[1] * alpha)
            buf[i + 2] = int(buf[i + 2] * inv + color[2] * alpha)


_blend_tables = {}


def fill_span(y, x0, x1, color, alpha):
    if y < 0 or y >= CH:
        return
    x0 = max(0, x0)
    x1 = min(CW - 1, x1)
    if x1 < x0:
        return
    i = (y * CW + x0) * 3
    if alpha >= 1.0:
        row = bytes(color) * (x1 - x0 + 1)
        buf[i:i + len(row)] = row
    else:
        # per-channel byte tables keep big translucent glows fast in C
        key = (color, round(alpha, 3))
        tables = _blend_tables.get(key)
        if tables is None:
            inv = 1.0 - alpha
            tables = tuple(bytes(int(v * inv + color[k] * alpha)
                                 for v in range(256)) for k in range(3))
            _blend_tables[key] = tables
        seg = bytes(buf[i:i + (x1 - x0 + 1) * 3])
        out = bytearray(len(seg))
        out[0::3] = seg[0::3].translate(tables[0])
        out[1::3] = seg[1::3].translate(tables[1])
        out[2::3] = seg[2::3].translate(tables[2])
        buf[i:i + len(seg)] = out


def rect(x, y, w, h, color, alpha=1.0):
    x0, y0 = int(x * SS), int(y * SS)
    x1, y1 = int((x + w) * SS) - 1, int((y + h) * SS) - 1
    for yy in range(y0, y1 + 1):
        fill_span(yy, x0, x1, color, alpha)


def polygon(points, color, alpha=1.0):
    pts = [(p[0] * SS, p[1] * SS) for p in points]
    ys = [p[1] for p in pts]
    y0, y1 = int(min(ys)), int(max(ys))
    n = len(pts)
    for yy in range(y0, y1 + 1):
        yc = yy + 0.5
        nodes = []
        for i in range(n):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % n]
            if (ay <= yc < by) or (by <= yc < ay):
                nodes.append(ax + (yc - ay) * (bx - ax) / (by - ay))
        nodes.sort()
        for k in range(0, len(nodes) - 1, 2):
            fill_span(yy, int(math.ceil(nodes[k])), int(math.floor(nodes[k + 1])),
                      color, alpha)


def ellipse(cx, cy, rx, ry, color, alpha=1.0):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    y0, y1 = int(cy - ry), int(cy + ry)
    for yy in range(y0, y1 + 1):
        t = (yy + 0.5 - cy) / ry
        if abs(t) >= 1.0:
            continue
        dx = rx * math.sqrt(1.0 - t * t)
        fill_span(yy, int(cx - dx), int(cx + dx), color, alpha)


def circle(cx, cy, r, color, alpha=1.0):
    ellipse(cx, cy, r, r, color, alpha)


def capsule(x1, y1, x2, y2, r, color, alpha=1.0):
    x1, y1, x2, y2, r = x1 * SS, y1 * SS, x2 * SS, y2 * SS, r * SS
    lo_x, hi_x = int(min(x1, x2) - r), int(max(x1, x2) + r)
    lo_y, hi_y = int(min(y1, y2) - r), int(max(y1, y2) + r)
    dx, dy = x2 - x1, y2 - y1
    length2 = dx * dx + dy * dy or 1.0
    r2 = r * r
    for yy in range(lo_y, hi_y + 1):
        run_start = None
        for xx in range(lo_x, hi_x + 2):
            inside = False
            if xx <= hi_x:
                t = ((xx - x1) * dx + (yy - y1) * dy) / length2
                t = max(0.0, min(1.0, t))
                px, py = x1 + t * dx - xx, y1 + t * dy - yy
                inside = px * px + py * py <= r2
            if inside and run_start is None:
                run_start = xx
            elif not inside and run_start is not None:
                fill_span(yy, run_start, xx - 1, color, alpha)
                run_start = None


def polyline(points, r, color, alpha=1.0):
    for i in range(len(points) - 1):
        capsule(points[i][0], points[i][1], points[i + 1][0],
                points[i + 1][1], r, color, alpha)


def arc_line(cx, cy, rx, ry, a0, a1, r, color, alpha=1.0, steps=28):
    pts = []
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    polyline(pts, r, color, alpha)


def rounded_rect(x, y, w, h, rad, color, alpha=1.0):
    rect(x + rad, y, w - 2 * rad, h, color, alpha)
    rect(x, y + rad, w, h - 2 * rad, color, alpha)
    for cx, cy in ((x + rad, y + rad), (x + w - rad, y + rad),
                   (x + rad, y + h - rad), (x + w - rad, y + h - rad)):
        circle(cx, cy, rad, color, alpha)


def outline_rounded(x, y, w, h, rad, thick, color, alpha=1.0):
    rounded_rect(x, y, w, h, rad, color, alpha)
    # caller redraws the interior afterwards; helper kept for the door frame


# ---------------------------------------------------------------- palette
INK = (24, 30, 48)
NIGHT = (10, 16, 34)
WALL = (46, 90, 104)
WALL_D = (34, 70, 84)
WALL_L = (74, 126, 134)
SHELF = (150, 196, 198)
SHELF_F = (104, 156, 162)
CREAM = (255, 243, 214)
WARM = (255, 205, 110)
YELLOW = (255, 205, 48)
YELLOW_D = (232, 164, 28)
YELLOW_L = (255, 230, 130)
RED = (222, 52, 48)
RED_D = (172, 32, 38)
GREEN = (74, 178, 84)
GREEN_D = (42, 128, 58)
GREEN_L = (150, 222, 130)
ORANGE = (246, 130, 36)
BROWN = (96, 58, 36)
WHITE = (252, 250, 244)
PINK = (255, 150, 150)
TEAL_SHADOW = (26, 54, 70)


def face(cx, cy, scale, look_x, look_y, mouth="open", brow=False):
    """Two eyes glancing one way, plus a mouth. No words anywhere."""
    for sgn in (-1, 1):
        ex = cx + sgn * 26 * scale
        ellipse(ex, cy, 15 * scale, 18 * scale, WHITE)
        circle(ex + look_x * 6 * scale, cy + look_y * 7 * scale,
               7.5 * scale, INK)
        circle(ex + look_x * 6 * scale + 2.5 * scale,
               cy + look_y * 7 * scale - 2.5 * scale, 2.4 * scale, WHITE)
        if brow:
            capsule(ex - 13 * scale, cy - 26 * scale + (6 if sgn < 0 else 0) * scale,
                    ex + 13 * scale, cy - 26 * scale + (0 if sgn < 0 else 6) * scale,
                    4.5 * scale, INK)
    my = cy + 34 * scale
    if mouth == "open":
        ellipse(cx, my, 15 * scale, 19 * scale, (110, 34, 40))
        ellipse(cx, my + 8 * scale, 9 * scale, 8 * scale, (232, 110, 120))
    elif mouth == "grin":
        arc_line(cx, my - 12 * scale, 22 * scale, 20 * scale,
                 math.radians(15), math.radians(165), 5 * scale, INK)
    elif mouth == "grimace":
        rounded_rect(cx - 24 * scale, my - 9 * scale, 48 * scale, 20 * scale,
                     8 * scale, WHITE)
        for k in (-12, 0, 12):
            capsule(cx + k * scale, my - 8 * scale, cx + k * scale,
                    my + 10 * scale, 2.2 * scale, INK)
        capsule(cx - 24 * scale, my + 1 * scale, cx + 24 * scale,
                my + 1 * scale, 2.2 * scale, INK)
    elif mouth == "sleep":
        circle(cx, my, 7 * scale, (110, 60, 70))
    ellipse(cx - 44 * scale, cy + 22 * scale, 13 * scale, 8 * scale, PINK, 0.55)
    ellipse(cx + 44 * scale, cy + 22 * scale, 13 * scale, 8 * scale, PINK, 0.55)


def arm(points, color, r=11):
    polyline(points, r, color)
    circle(points[-1][0], points[-1][1], r + 4, WHITE)


def shoe(x, y, flip=1):
    ellipse(x, y, 34, 15, RED)
    ellipse(x + flip * 18, y - 2, 20, 13, RED_D)
    rect(x - 34, y + 8, 70, 9, WHITE)


def draw_background():
    # night kitchen darkness around the open fridge
    for yy in range(CH):
        t = yy / CH
        c = (int(NIGHT[0] + 14 * t), int(NIGHT[1] + 18 * t),
             int(NIGHT[2] + 30 * t))
        fill_span(yy, 0, CW - 1, c, 1.0)
    # fridge carcass: outer shell, then interior
    rounded_rect(58, 30, 908, 964, 46, (30, 46, 66))
    rounded_rect(78, 50, 868, 924, 36, (18, 34, 52))
    rounded_rect(104, 76, 816, 872, 26, WALL_D)
    # back wall with a soft vertical falloff painted in bands
    for i in range(40):
        t = i / 40
        c = tuple(int(WALL_L[k] * (1 - t) + WALL[k] * t) for k in range(3))
        rect(140, 96 + i * 20.4, 744, 21, c)
    # side walls in perspective
    polygon([(104, 76), (140, 96), (140, 912), (104, 948)], WALL_D)
    polygon([(920, 76), (884, 96), (884, 912), (920, 948)], WALL_D)
    # door bins hinted on both inner edges
    for side_x in (112, 884):
        for bin_y in (210, 470, 720):
            rounded_rect(side_x, bin_y, 28, 150, 10, (126, 178, 182), 0.5)
    # ceiling panel + bulb housing
    rect(140, 96, 744, 34, (120, 172, 176))
    rounded_rect(452, 96, 120, 40, 14, CREAM)
    # shelves: slab + front lip + shadow beneath
    for shelf_y in (322, 768):
        rect(140, shelf_y + 18, 744, 26, TEAL_SHADOW, 0.55)
        rect(132, shelf_y, 760, 18, SHELF)
        rect(132, shelf_y + 12, 760, 14, SHELF_F)
        for gx in range(170, 880, 46):
            capsule(gx, shelf_y + 3, gx, shelf_y + 15, 2.5, SHELF_F, 0.7)
    # crisper drawer at the very bottom
    rounded_rect(168, 906, 688, 40, 12, (110, 164, 168), 0.85)
    rounded_rect(452, 918, 120, 12, 6, TEAL_SHADOW, 0.8)


def draw_glow():
    # warm bulb glow: layered translucent ellipses, then a light cone
    for i in range(14):
        r = 440 - i * 27
        ellipse(512, 190, r, r * 0.82, WARM, 0.028)
    polygon([(462, 150), (562, 150), (800, 768), (224, 768)], WARM, 0.10)
    ellipse(512, 768, 320, 34, WARM, 0.22)   # pool of light on the stage
    # the bulb itself
    circle(512, 152, 40, (255, 236, 170))
    circle(512, 152, 27, (255, 250, 220))
    capsule(512, 112, 512, 126, 7, BROWN)
    for ang in (-70, -35, 0, 35, 70):
        a = math.radians(ang + 90)
        capsule(512 + 52 * math.cos(a), 152 + 52 * math.sin(a),
                512 + 70 * math.cos(a), 152 + 70 * math.sin(a), 5, WARM, 0.9)


def draw_clock():
    # little wall clock, hands on three -- the only time-telling needed
    circle(798, 196, 52, TEAL_SHADOW)
    circle(798, 196, 46, CREAM)
    for k in range(12):
        a = k * math.pi / 6
        capsule(798 + 36 * math.cos(a), 196 + 36 * math.sin(a),
                798 + 41 * math.cos(a), 196 + 41 * math.sin(a), 3, INK)
    capsule(798, 196, 798, 168, 6, INK)          # minute hand up
    capsule(798, 196, 828, 196, 6, RED)          # hour hand on three
    circle(798, 196, 7, INK)


def draw_top_shelf_sleepers():
    # yogurt cup in a nightcap, asleep through the party
    polygon([(196, 322), (210, 238), (286, 238), (300, 322)], WHITE)
    rounded_rect(204, 224, 88, 22, 9, (120, 170, 230))
    polygon([(214, 230), (262, 176), (300, 222)], (90, 120, 220))
    circle(262, 172, 15, WHITE)
    arc_line(232, 282, 13, 9, math.radians(10), math.radians(170), 4, INK)
    arc_line(268, 282, 13, 9, math.radians(10), math.radians(170), 4, INK)
    circle(250, 302, 7, (110, 60, 70))
    # butter dish, one eye cracked open at the noise
    rounded_rect(664, 282, 150, 40, 12, (170, 214, 220), 0.75)
    rounded_rect(682, 250, 114, 38, 12, (255, 226, 130))
    ellipse(716, 266, 11, 6, WHITE)
    circle(716, 268, 4, INK)
    arc_line(748, 262, 11, 7, math.radians(10), math.radians(170), 4, INK)
    capsule(724, 282, 752, 282, 4, INK)


def bottle_ketchup(x, base):
    ellipse(x, base + 8, 62, 13, TEAL_SHADOW, 0.6)
    rounded_rect(x - 54, base - 218, 108, 218, 30, RED)
    polygon([(x - 54, base - 190), (x + 54, base - 190), (x + 26, base - 262),
             (x - 26, base - 262)], RED)
    rect(x - 26, base - 292, 52, 34, RED_D)
    polygon([(x - 26, base - 292), (x + 26, base - 292), (x, base - 330)], RED_D)
    rounded_rect(x - 40, base - 168, 80, 96, 16, CREAM)
    circle(x, base - 132, 24, RED)
    capsule(x, base - 158, x + 4, base - 172, 5, GREEN_D)
    ellipse(x - 30, base - 196, 12, 52, WHITE, 0.35)
    face(x, base - 214, 0.72, 1, -1, "grin")


def bottle_soy(x, base):
    ellipse(x, base + 8, 58, 13, TEAL_SHADOW, 0.6)
    rounded_rect(x - 50, base - 206, 100, 206, 26, (64, 40, 34))
    polygon([(x - 50, base - 178), (x + 50, base - 178), (x + 20, base - 252),
             (x - 20, base - 252)], (64, 40, 34))
    rect(x - 21, base - 286, 42, 38, RED)
    rounded_rect(x - 38, base - 156, 76, 92, 14, (246, 214, 150))
    ellipse(x, base - 110, 22, 28, (120, 70, 40))
    ellipse(x - 27, base - 182, 11, 48, WHITE, 0.28)
    face(x, base - 200, 0.72, -1, -1, "open")


def celery_bar():
    # the limbo bar: one long celery stalk, leaves at the far end
    pts = [(238, 452), (400, 442), (560, 440), (720, 444), (806, 452)]
    polyline(pts, 17, GREEN_D)
    polyline([(x, y - 5) for x, y in pts], 12, GREEN)
    polyline([(x, y - 9) for x, y in pts], 5, GREEN_L)
    for ang, ln in ((-46, 46), (-16, 56), (14, 50), (42, 40)):
        a = math.radians(ang)
        ex, ey = 806 + ln * math.cos(a), 452 + ln * math.sin(a) - 10
        capsule(806, 452, ex, ey, 7, GREEN)
        ellipse(ex, ey, 17, 10, GREEN_L)
        ellipse(ex, ey, 9, 6, GREEN)


def banana_dancer():
    # body: a tapered crescent spine leaning back, head low at the left
    spine = []
    p0, p1, p2 = (368, 548), (452, 452), (636, 700)
    for i in range(41):
        t = i / 40
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        spine.append((x, y, t))
    left, right = [], []
    for i, (x, y, t) in enumerate(spine):
        j = min(i + 1, 40)
        k = max(i - 1, 0)
        dx, dy = spine[j][0] - spine[k][0], spine[j][1] - spine[k][1]
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln
        half = 30 + 38 * math.sin(math.pi * min(1.0, 0.15 + t * 0.95))
        if t > 0.9:
            half *= 1.0 - (t - 0.9) * 5.0
        left.append((x + nx * half, y + ny * half))
        right.append((x - nx * half, y - ny * half))
    ellipse(540, 776, 190, 20, TEAL_SHADOW, 0.55)      # stage shadow
    # legs first, knees bent, sneakers planted on the shelf
    polyline([(596, 668), (566, 716), (548, 752)], 13, YELLOW_D)
    polyline([(628, 690), (646, 722), (640, 752)], 13, YELLOW_D)
    shoe(540, 756, -1)
    shoe(648, 756, 1)
    # arms flailing for balance, hands clear of the celery bar
    arm([(470, 548), (420, 612), (372, 648)], YELLOW_D)
    arm([(528, 566), (600, 548), (648, 500)], YELLOW_D)
    # peel curls at the head end: thick rounded strokes, pale inside
    for pts in ([(376, 540), (322, 506), (296, 458)],
                [(378, 572), (330, 592), (306, 632)],
                [(392, 528), (362, 470), (366, 424)]):
        polyline(pts, 21, YELLOW_D)
        polyline([(x + 5, y + 4) for x, y in pts], 12, YELLOW_L)
    polygon(left + right[::-1], YELLOW)
    # ridge line and a soft highlight along the belly
    ridge = [(x + 16, y + 10) for x, y, t in spine[3:36]]
    polyline(ridge, 6, YELLOW_D, 0.8)
    shine = [(x - 22, y - 16) for x, y, t in spine[5:30]]
    polyline(shine, 10, YELLOW_L, 0.75)
    # brown tip at the far end, spots of effort
    circle(636, 700, 17, BROWN)
    for sx, sy in ((500, 540), (548, 596), (470, 500)):
        ellipse(sx, sy, 9, 6, (196, 140, 60), 0.8)
    face(398, 556, 1.0, 0, -1, "grimace", brow=True)
    # sweat drops flying off
    for sx, sy, r in ((318, 470, 13), (352, 424, 10), (452, 438, 11)):
        polygon([(sx, sy - r * 1.7), (sx - r, sy + r * 0.6),
                 (sx + r, sy + r * 0.6)], (140, 210, 255))
        circle(sx, sy + r * 0.4, r * 0.85, (140, 210, 255))
        circle(sx - r * 0.3, sy + r * 0.1, r * 0.3, WHITE)


def audience():
    base = 902
    # tomato, arms up
    ellipse(252, base + 4, 66, 12, TEAL_SHADOW, 0.6)
    arm([(206, 856), (164, 812), (150, 764)], RED_D)
    arm([(298, 856), (340, 812), (356, 764)], RED_D)
    circle(252, 848, 58, RED)
    ellipse(230, 824, 20, 13, WHITE, 0.4)
    for ang in (-140, -95, -50):
        a = math.radians(ang)
        capsule(252, 796, 252 + 34 * math.cos(a), 796 + 30 * math.sin(a),
                8, GREEN_D)
    capsule(252, 798, 258, 772, 7, GREEN_D)
    face(252, 842, 0.8, 0, -1, "open")
    # egg, still half in its shell, cheering
    ellipse(446, base + 4, 56, 11, TEAL_SHADOW, 0.6)
    arm([(410, 864), (382, 830), (378, 796)], (226, 214, 196))
    arm([(482, 864), (512, 830), (516, 796)], (226, 214, 196))
    ellipse(446, 844, 50, 62, WHITE)
    polygon([(398, 878), (420, 856), (442, 878), (464, 856), (486, 878),
             (494, 902), (398, 902)], (240, 226, 204))
    face(446, 834, 0.78, 0, -1, "grin")
    # cheese wedge with holes, whooping
    ellipse(636, base + 4, 74, 12, TEAL_SHADOW, 0.6)
    arm([(618, 876), (584, 842), (576, 806)], YELLOW_D)
    arm([(698, 842), (728, 810), (736, 774)], YELLOW_D)
    polygon([(566, 902), (706, 902), (706, 792)], (255, 190, 60))
    polygon([(566, 902), (706, 902), (706, 872), (596, 872)], YELLOW_D)
    for hx, hy, hr in ((664, 872, 15), (688, 830, 11), (632, 886, 9)):
        circle(hx, hy, hr, (232, 158, 36))
    face(656, 838, 0.72, 0, -1, "open")
    # carrot, leaning in, leafy hair bouncing
    ellipse(822, base + 4, 50, 11, TEAL_SHADOW, 0.6)
    arm([(796, 838), (762, 806), (754, 770)], ORANGE)
    arm([(848, 838), (882, 806), (890, 770)], ORANGE)
    polygon([(784, 784), (860, 784), (822, 906)], ORANGE)
    for yy, ww in ((852, 20), (876, 13)):
        capsule(822 - ww, yy, 822 + ww, yy, 4, (206, 96, 24))
    for ang in (-118, -90, -62):
        a = math.radians(ang)
        capsule(822, 786, 822 + 38 * math.cos(a), 786 + 46 * math.sin(a),
                8, GREEN)
        ellipse(822 + 42 * math.cos(a), 786 + 50 * math.sin(a), 14, 10, GREEN_L)
    face(822, 812, 0.72, 0, -1, "grin")


def cold_mist():
    for cx, cy, rx in ((240, 700, 90), (790, 690, 100), (330, 372, 80),
                       (700, 380, 86), (512, 884, 150)):
        ellipse(cx, cy, rx, 20, WHITE, 0.10)
        ellipse(cx + 30, cy - 14, rx * 0.6, 15, WHITE, 0.08)


def draw():
    draw_background()
    draw_glow()
    draw_clock()
    draw_top_shelf_sleepers()
    # holders stand on the stage shelf and grip the celery ends
    bottle_ketchup(228, 768)
    bottle_soy(812, 768)
    arm([(182, 628), (166, 536), (214, 462)], RED_D)
    arm([(856, 628), (872, 536), (824, 462)], (64, 40, 34))
    celery_bar()
    banana_dancer()
    audience()
    # a few confetti flecks drifting over the stage
    flecks = ((330, 700, RED), (700, 660, GREEN_L), (610, 712, PINK),
              (410, 664, (140, 210, 255)), (752, 724, WARM), (286, 646, WARM))
    for fx, fy, fc in flecks:
        capsule(fx - 9, fy + 6, fx + 9, fy - 6, 5, fc, 0.9)
    cold_mist()
    # darken the corners so the bulb pool stays the focal point
    for cx, cy in ((0, 0), (1024, 0), (0, 1024), (1024, 1024)):
        for i in range(8):
            ellipse(cx, cy, 480 - i * 42, 480 - i * 42, (4, 8, 20), 0.045)


def write_png(path):
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        top = (2 * y) * CW * 3
        bot = (2 * y + 1) * CW * 3
        for x in range(W):
            i = top + 6 * x
            j = bot + 6 * x
            raw.append((buf[i] + buf[i + 3] + buf[j] + buf[j + 3] + 2) >> 2)
            raw.append((buf[i + 1] + buf[i + 4] + buf[j + 1] + buf[j + 4] + 2) >> 2)
            raw.append((buf[i + 2] + buf[i + 5] + buf[j + 2] + buf[j + 5] + 2) >> 2)

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body +
                struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    draw()
    write_png(os.path.join(out_dir, "entry.png"))


if __name__ == "__main__":
    main()
