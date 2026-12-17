#!/usr/bin/env python3
"""A tiny earnest kitchen robot, dusted in flour, proudly holding up a
hilariously lopsided sourdough loaf like a trophy.

Pure standard library: a small supersampled rasterizer (2x) with
anti-aliasing by box downsampling, and a hand-written PNG encoder.
Deterministic: fixed seed, no timestamps.
"""
import math
import os
import random
import struct
import zlib

W = 1024
SS = 2
S = W * SS

# RGB framebuffer at supersampled resolution.
buf = bytearray(S * S * 3)


def clamp(v, lo=0, hi=255):
    return lo if v < lo else hi if v > hi else int(v)


def mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def put(x, y, color, alpha=1.0):
    if 0 <= x < S and 0 <= y < S:
        i = (y * S + x) * 3
        if alpha >= 1.0:
            buf[i] = clamp(color[0])
            buf[i + 1] = clamp(color[1])
            buf[i + 2] = clamp(color[2])
        else:
            ia = 1.0 - alpha
            buf[i] = clamp(buf[i] * ia + color[0] * alpha)
            buf[i + 1] = clamp(buf[i + 1] * ia + color[1] * alpha)
            buf[i + 2] = clamp(buf[i + 2] * ia + color[2] * alpha)


def span(y, x0, x1, color, alpha=1.0):
    """Fill a horizontal run (supersampled coords)."""
    if y < 0 or y >= S:
        return
    x0 = max(0, x0)
    x1 = min(S - 1, x1)
    if x1 < x0:
        return
    base = (y * S + x0) * 3
    n = x1 - x0 + 1
    if alpha >= 1.0:
        px = bytes((clamp(color[0]), clamp(color[1]), clamp(color[2])))
        buf[base:base + n * 3] = px * n
    else:
        ia = 1.0 - alpha
        r, g, b = color[0] * alpha, color[1] * alpha, color[2] * alpha
        for k in range(base, base + n * 3, 3):
            buf[k] = clamp(buf[k] * ia + r)
            buf[k + 1] = clamp(buf[k + 1] * ia + g)
            buf[k + 2] = clamp(buf[k + 2] * ia + b)


def ellipse(cx, cy, rx, ry, color, alpha=1.0, rot=0.0):
    """Filled ellipse in 1024-space, optional rotation (radians)."""
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    if rot == 0.0:
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            span(y, int(cx - dx), int(cx + dx), color, alpha)
    else:
        ext = math.sqrt(rx * rx + ry * ry)
        c, s = math.cos(rot), math.sin(rot)
        for y in range(int(cy - ext), int(cy + ext) + 1):
            for x in range(int(cx - ext), int(cx + ext) + 1):
                dx, dy = x - cx, y - cy
                u = (dx * c + dy * s) / rx
                v = (-dx * s + dy * c) / ry
                if u * u + v * v <= 1.0:
                    put(x, y, color, alpha)


def circle(cx, cy, r, color, alpha=1.0):
    ellipse(cx, cy, r, r, color, alpha)


def rrect(x, y, w, h, r, color, alpha=1.0):
    """Rounded rectangle, 1024-space."""
    x, y, w, h, r = x * SS, y * SS, w * SS, h * SS, r * SS
    for yy in range(int(y), int(y + h) + 1):
        if yy < y + r:
            dy = (y + r) - yy
        elif yy > y + h - r:
            dy = yy - (y + h - r)
        else:
            dy = 0
        inset = r - math.sqrt(max(0.0, r * r - dy * dy)) if dy else 0
        span(yy, int(x + inset), int(x + w - inset), color, alpha)


def polygon(points, color, alpha=1.0):
    """Filled polygon (scanline), points in 1024-space."""
    pts = [(p[0] * SS, p[1] * SS) for p in points]
    ys = [p[1] for p in pts]
    n = len(pts)
    for y in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            span(y, int(xs[i]), int(xs[i + 1]), color, alpha)


def thick_line(points, width, color, alpha=1.0, closed=False):
    """Polyline with round joints/caps, 1024-space."""
    pts = [(p[0] * SS, p[1] * SS) for p in points]
    if closed:
        pts = pts + [pts[0]]
    hw = width * SS / 2.0
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy or 1.0
        for y in range(int(min(y1, y2) - hw), int(max(y1, y2) + hw) + 1):
            for x in range(int(min(x1, x2) - hw), int(max(x1, x2) + hw) + 1):
                t = ((x - x1) * dx + (y - y1) * dy) / length2
                t = 0.0 if t < 0 else 1.0 if t > 1 else t
                px, py = x1 + t * dx, y1 + t * dy
                if (x - px) ** 2 + (y - py) ** 2 <= hw * hw:
                    put(x, y, color, alpha)


def bezier(p0, p1, p2, p3, steps=28):
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        out.append((
            u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
            u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
        ))
    return out


def ellipse_outline(cx, cy, rx, ry, width, color, alpha=1.0, a0=0.0, a1=2 * math.pi):
    pts = []
    steps = 72
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    thick_line(pts, width, color, alpha)


def gradient_wall(top, bottom, y_end):
    for y in range(S):
        t = min(1.0, (y / SS) / y_end)
        c = mix(top, bottom, t)
        span(y, 0, S - 1, c)


# Palette
CREAM = (252, 238, 214)
PEACH = (247, 205, 158)
WALL_DARK = (238, 178, 128)
WOOD = (172, 112, 70)
WOOD_DARK = (138, 84, 50)
WOOD_LINE = (118, 68, 40)
TEAL = (110, 184, 168)
TEAL_DARK = (74, 148, 136)
TEAL_DEEP = (52, 116, 108)
MINT = (168, 220, 204)
ORANGE = (238, 133, 74)
CORAL = (232, 104, 84)
PINK = (248, 156, 150)
INK = (58, 44, 40)
BREAD = (226, 156, 74)
BREAD_LIGHT = (244, 190, 104)
BREAD_DARK = (186, 112, 48)
CRUST = (150, 84, 38)
FLOUR = (255, 252, 244)
WHITE = (255, 253, 248)
SAGE = (140, 168, 120)
TERRA = (204, 110, 76)


def draw_background():
    gradient_wall(CREAM, PEACH, 820)
    # soft warm vignette glow behind the hero
    for r, a in ((430, 0.10), (350, 0.10), (270, 0.10)):
        circle(512, 470, r, (255, 246, 220), a)
    # arched window, upper left, quiet
    rrect(66, 92, 196, 268, 92, SAGE)
    rrect(84, 110, 160, 232, 76, (214, 234, 226))
    circle(150, 176, 34, (252, 214, 120))
    ellipse(196, 300, 74, 44, (168, 200, 158))
    ellipse(120, 322, 66, 38, (146, 184, 140))
    thick_line([(164, 112), (164, 340)], 9, SAGE)
    thick_line([(86, 232), (242, 232)], 9, SAGE)
    rrect(52, 352, 224, 20, 9, WOOD)
    # little plant on the sill
    polygon([(196, 352), (236, 352), (228, 316), (204, 316)], TERRA)
    for ang, ln in ((-0.9, 44), (-0.4, 56), (0.1, 60), (0.6, 50), (1.0, 38)):
        x2 = 216 + ln * math.sin(ang)
        y2 = 318 - ln * math.cos(ang)
        thick_line([(216, 318), (x2, y2)], 7, (96, 148, 96))
        ellipse(x2, y2, 13, 8, (116, 170, 108), rot=ang)
    # hanging lamp, upper right
    thick_line([(842, 0), (842, 118)], 7, INK)
    for r, a in ((190, 0.07), (140, 0.08), (95, 0.09)):
        circle(842, 196, r, (255, 222, 150), a)
    polygon([(780, 188), (904, 188), (868, 112), (816, 112)], TERRA)
    ellipse(842, 190, 62, 13, (176, 88, 60))
    circle(842, 202, 27, (255, 226, 158))
    circle(842, 202, 15, (255, 242, 200))
    # bunting string across the top, subtle
    pts = bezier((268, 44), (430, 108), (600, 108), (756, 40))
    thick_line(pts, 4, (176, 128, 92), 0.8)
    flag_colors = [CORAL, (244, 190, 104), TEAL, PINK, SAGE, ORANGE]
    for i, t in enumerate((0.12, 0.27, 0.42, 0.57, 0.72, 0.87)):
        idx = int(t * (len(pts) - 1))
        x, y = pts[idx]
        polygon([(x - 24, y), (x + 24, y), (x, y + 46)], flag_colors[i], 0.92)
    # counter
    rrect(-10, 806, 1044, 60, 10, WOOD)
    rrect(-10, 856, 1044, 180, 4, WOOD_DARK)
    thick_line([(0, 806), (1024, 806)], 6, (196, 136, 88))
    for x in (128, 330, 700, 896):
        thick_line([(x, 862), (x, 1024)], 5, WOOD_LINE, 0.55)
    for y in (838,):
        thick_line([(0, y), (1024, y)], 4, WOOD_LINE, 0.35)


def draw_props():
    # flour sack, lower left on the counter
    ellipse(150, 852, 86, 16, (90, 52, 34), 0.25)
    polygon([(92, 852), (104, 724), (196, 724), (210, 852)], (238, 222, 192))
    ellipse(150, 726, 48, 20, (250, 240, 216))
    ellipse(150, 720, 34, 13, FLOUR)
    thick_line([(104, 724), (92, 852)], 6, (206, 184, 148))
    thick_line([(196, 724), (210, 852)], 6, (206, 184, 148))
    ellipse(150, 792, 34, 30, (244, 196, 120), 0.85)
    ellipse(150, 786, 20, 15, BREAD_LIGHT)
    # mixing bowl, lower right
    ellipse(872, 852, 96, 15, (90, 52, 34), 0.25)
    bowl = bezier((782, 768), (790, 846), (954, 846), (962, 768))
    polygon(bowl + [(962, 768), (782, 768)], CORAL)
    ellipse(872, 768, 90, 17, (246, 140, 116))
    ellipse(872, 766, 74, 12, (250, 238, 214))
    thick_line(bezier((812, 812), (872, 838), (932, 812), (944, 790)), 7,
               (255, 220, 205), 0.8)
    # wooden spoon resting in the bowl
    thick_line([(918, 762), (982, 668)], 13, WOOD)
    ellipse(988, 656, 17, 24, (196, 140, 90), rot=0.6)
    # scattered flour on the counter
    rng = random.Random(7)
    for _ in range(46):
        x = rng.uniform(60, 970)
        y = rng.uniform(818, 862)
        ellipse(x, y, rng.uniform(4, 15), rng.uniform(2, 5), FLOUR,
                rng.uniform(0.25, 0.6))
    # tiny flour footprints trailing in
    for i, (x, y) in enumerate(((258, 884), (306, 902), (352, 884), (398, 902))):
        ellipse(x, y, 15, 8, FLOUR, 0.75, rot=0.25 if i % 2 else -0.25)


def loaf_outline():
    """Lopsided loaf silhouette: slumped flat left, ballooned right."""
    pts = []
    pts += bezier((240, 372), (232, 312), (262, 272), (332, 258))   # droopy flat left
    pts += bezier((332, 258), (424, 242), (478, 188), (568, 158))   # rising slope
    pts += bezier((568, 158), (684, 120), (792, 170), (812, 268))   # huge balloon top
    pts += bezier((812, 268), (826, 344), (796, 396), (718, 406))   # right side
    pts += bezier((718, 406), (560, 430), (384, 426), (298, 408))   # bottom
    pts += bezier((298, 408), (262, 400), (244, 390), (240, 372))
    return pts


def draw_loaf():
    pts = loaf_outline()
    # soft shadow the loaf casts on the robot / wall
    shadow = [(x + 10, y + 26) for x, y in pts]
    polygon(shadow, (196, 128, 84), 0.18)
    polygon(pts, BREAD)
    # baked colour patches, kept inside the silhouette
    ellipse(640, 252, 150, 86, BREAD_LIGHT, 0.75, rot=-0.25)
    ellipse(420, 300, 120, 62, BREAD_LIGHT, 0.55, rot=0.15)
    ellipse(700, 330, 96, 52, BREAD_DARK, 0.45, rot=0.2)
    ellipse(330, 350, 66, 34, BREAD_DARK, 0.4, rot=-0.1)
    ellipse(560, 380, 150, 30, BREAD_DARK, 0.35)
    ellipse(742, 216, 62, 36, (252, 214, 140), 0.8, rot=-0.4)
    # the great score slash, opening pale
    slash = bezier((368, 300), (492, 224), (624, 198), (730, 238))
    thick_line(slash, 36, CRUST, 0.85)
    thick_line(slash, 23, (250, 224, 176))
    thick_line(bezier((392, 292), (508, 228), (626, 208), (706, 240)), 8,
               (255, 240, 206))
    # toasted lip along the lower edge of the slash
    thick_line(bezier((384, 314), (504, 242), (630, 218), (724, 254)), 9,
               BREAD_DARK, 0.65)
    # a second, sadder little slash on the slumped side
    small = bezier((286, 316), (322, 300), (356, 296), (386, 304))
    thick_line(small, 16, CRUST, 0.8)
    thick_line(small, 9, (250, 224, 176))
    # flour dusting on the crust
    rng = random.Random(11)
    for _ in range(70):
        x = rng.uniform(300, 770)
        y = rng.uniform(190, 390)
        # keep speckles roughly inside: reject below the belly line
        if y > 405 - 0.00035 * (x - 530) ** 2:
            continue
        circle(x, y, rng.uniform(2, 5.5), FLOUR, rng.uniform(0.35, 0.8))
    # cartoon outline
    thick_line(pts, 9, CRUST, closed=True)
    # steam: two curls and one hopeful heart
    for x0, ph in ((430, 0.0), (560, 1.4)):
        steam = []
        for i in range(25):
            t = i / 24
            steam.append((x0 + 26 * math.sin(ph + t * 5.2), 176 - t * 96))
        thick_line(steam, 13, WHITE, 0.55)
    heart = []
    for i in range(41):
        t = 2 * math.pi * i / 40
        hx = 16 * math.sin(t) ** 3
        hy = (13 * math.cos(t) - 5 * math.cos(2 * t)
              - 2 * math.cos(3 * t) - math.cos(4 * t))
        heart.append((716 + hx * 2.1, 96 - hy * 2.1))
    thick_line(heart, 11, WHITE, 0.75, closed=True)


def draw_robot():
    # ground shadow
    ellipse(512, 868, 240, 30, (90, 52, 34), 0.30)
    ellipse(512, 862, 180, 22, (90, 52, 34), 0.25)
    # stubby legs and big shoes
    rrect(442, 788, 44, 58, 18, TEAL_DARK)
    rrect(538, 788, 44, 58, 18, TEAL_DARK)
    ellipse(458, 852, 58, 24, ORANGE)
    ellipse(574, 852, 58, 24, ORANGE)
    ellipse(440, 844, 30, 12, (250, 170, 110))
    ellipse(556, 844, 30, 12, (250, 170, 110))
    thick_line(bezier((404, 862), (458, 876), (512, 862), (514, 852)), 6, CRUST)
    thick_line(bezier((520, 862), (574, 876), (628, 862), (630, 852)), 6, CRUST)
    # arms raised high, holding the loaf like a trophy (behind loaf edge)
    for sx, hx, bend in ((356, 300, -46), (668, 742, 46)):
        arm = bezier((sx, 610), (sx + bend, 520), (hx - bend * 0.4, 470), (hx, 404))
        thick_line(arm, 46, TEAL_DEEP)
        thick_line(arm, 34, TEAL)
        thick_line(bezier((sx, 604), (sx + bend, 516), (hx - bend * 0.4, 466),
                          (hx, 402)), 12, MINT, 0.8)
    # round body
    ellipse(512, 618, 196, 196, TEAL)
    ellipse(512, 660, 196, 154, TEAL_DARK, 0.35)
    ellipse(430, 520, 96, 120, MINT, 0.55, rot=0.4)
    ellipse_outline(512, 618, 196, 196, 9, TEAL_DEEP)
    # side ear knobs
    circle(318, 600, 34, ORANGE)
    circle(706, 600, 34, ORANGE)
    circle(318, 600, 17, (250, 184, 120))
    circle(706, 600, 17, (250, 184, 120))
    ellipse_outline(318, 600, 34, 34, 7, CRUST)
    ellipse_outline(706, 600, 34, 34, 7, CRUST)
    # apron
    apron = bezier((420, 668), (408, 760), (440, 806), (512, 810)) + \
        bezier((512, 810), (584, 806), (616, 760), (604, 668))
    polygon(apron + [(604, 668), (420, 668)], (255, 246, 228))
    thick_line(apron + [(604, 668), (420, 668)], 7, (214, 188, 150), closed=True)
    thick_line([(452, 668), (470, 596)], 10, (255, 246, 228))
    thick_line([(572, 668), (554, 596)], 10, (255, 246, 228))
    rrect(472, 730, 80, 56, 12, (250, 236, 208))
    thick_line([(472, 742), (552, 742)], 6, (214, 188, 150))
    # belly light
    circle(512, 700, 17, (255, 214, 110))
    circle(512, 700, 9, (255, 236, 170))
    # face plate
    ellipse(512, 566, 148, 118, (255, 244, 224))
    ellipse_outline(512, 566, 148, 118, 7, TEAL_DEEP, 0.85)
    # huge earnest eyes, gazing up at the loaf
    for ex in (456, 568):
        ellipse(ex, 548, 40, 48, WHITE)
        ellipse_outline(ex, 548, 40, 48, 6, INK, 0.9)
        circle(ex + 4, 532, 21, INK)
        circle(ex + 12, 522, 8, WHITE)
        circle(ex - 6, 542, 4.5, WHITE)
        # upper eyelid line, raised in wonder
        ellipse_outline(ex, 540, 42, 50, 7, INK, 1.0,
                        a0=math.pi * 1.08, a1=math.pi * 1.92)
    # raised brows
    thick_line(bezier((420, 496), (448, 480), (480, 480), (496, 494)), 9, INK)
    thick_line(bezier((528, 494), (544, 480), (576, 480), (604, 496)), 9, INK)
    # rosy cheeks
    ellipse(402, 606, 34, 20, PINK, 0.85, rot=-0.2)
    ellipse(622, 606, 34, 20, PINK, 0.85, rot=0.2)
    # proud open smile with a little tongue
    mouth = bezier((472, 618), (488, 656), (536, 656), (552, 618))
    polygon(mouth + [(552, 618), (472, 618)], (122, 58, 52))
    ellipse(512, 640, 24, 12, (244, 128, 128))
    thick_line(mouth, 7, INK)
    thick_line([(472, 618), (552, 618)], 7, INK)
    # chef hat, tilted with pride
    hat_cx, hat_cy, tilt = 360, 446, -0.48
    for dx, dy, r in ((-86, 6, 52), (-40, -34, 62), (22, -44, 66),
                      (78, -16, 54), (44, 14, 50), (-34, 16, 54)):
        x = hat_cx + dx * math.cos(tilt) - dy * math.sin(tilt)
        y = hat_cy + dx * math.sin(tilt) + dy * math.cos(tilt)
        circle(x, y, r, WHITE)
    for dx, dy, r in ((-40, -34, 62), (22, -44, 66)):
        x = hat_cx + dx * math.cos(tilt) - dy * math.sin(tilt)
        y = hat_cy + dx * math.sin(tilt) + dy * math.cos(tilt)
        ellipse_outline(x, y, r, r, 6, (216, 202, 186), 0.9,
                        a0=math.pi * 0.95, a1=math.pi * 1.75)
    band = [(hat_cx - 104, hat_cy + 34), (hat_cx + 104, hat_cy + 34),
            (hat_cx + 96, hat_cy + 78), (hat_cx - 96, hat_cy + 78)]
    band = [(hat_cx + (x - hat_cx) * math.cos(tilt) - (y - hat_cy) * math.sin(tilt),
             hat_cy + (x - hat_cx) * math.sin(tilt) + (y - hat_cy) * math.cos(tilt))
            for x, y in band]
    polygon(band, (250, 240, 222))
    thick_line(band, 7, (216, 202, 186), closed=True)
    # flour dusting: head, cheeks, shoulders, apron, hat
    rng = random.Random(23)
    zones = [
        (512, 452, 150, 40, 60),    # top of head
        (380, 560, 46, 90, 34),     # left cheek side
        (648, 560, 46, 90, 34),     # right cheek side
        (360, 660, 60, 60, 30),     # shoulders
        (664, 660, 60, 60, 30),
        (512, 740, 90, 62, 44),     # apron
        (378, 438, 100, 44, 30),    # hat
    ]
    for cx, cy, rx, ry, count in zones:
        for _ in range(count):
            a = rng.uniform(0, 2 * math.pi)
            d = math.sqrt(rng.uniform(0, 1))
            x = cx + rx * d * math.cos(a)
            y = cy + ry * d * math.sin(a)
            circle(x, y, rng.uniform(2.5, 7), FLOUR, rng.uniform(0.4, 0.95))
    # one proud flour handprint smudge on the apron
    ellipse(366, 716, 17, 21, FLOUR, 0.92, rot=-0.3)
    for fx, fy in ((348, 688), (362, 682), (376, 684), (388, 692)):
        ellipse(fx, fy, 6, 11, FLOUR, 0.9, rot=-0.2)
    # hands gripping the loaf (drawn over the loaf's lower edge)
    for hx, hy in ((300, 398), (742, 398)):
        circle(hx, hy, 34, TEAL)
        ellipse_outline(hx, hy, 34, 34, 7, TEAL_DEEP)
        for fx in (-20, 0, 20):
            ellipse(hx + fx, hy - 30, 11, 17, TEAL)
            ellipse_outline(hx + fx, hy - 30, 11, 17, 5, TEAL_DEEP, 0.9)
        circle(hx - 10, hy - 8, 12, MINT, 0.7)
        for _ in range(12):
            circle(hx + rng.uniform(-26, 26), hy + rng.uniform(-26, 26),
                   rng.uniform(2, 5), FLOUR, rng.uniform(0.5, 0.95))
    # flour puffs at the feet
    for x, y, r in ((392, 858, 19), (424, 868, 13), (622, 860, 17), (650, 870, 12)):
        circle(x, y, r, FLOUR, 0.4)
        circle(x, y - 6, r * 0.6, FLOUR, 0.45)


def render():
    draw_background()
    draw_props()
    draw_robot()   # arms + body; loaf drawn next covers arm tops
    draw_loaf()
    # redraw gripping hands over the loaf edge
    rng = random.Random(31)
    for hx, hy in ((300, 398), (742, 398)):
        circle(hx, hy, 34, TEAL)
        ellipse_outline(hx, hy, 34, 34, 7, TEAL_DEEP)
        for fx in (-20, 0, 20):
            ellipse(hx + fx, hy - 30, 11, 17, TEAL)
            ellipse_outline(hx + fx, hy - 30, 11, 17, 5, TEAL_DEEP, 0.9)
        circle(hx - 10, hy - 8, 12, MINT, 0.7)
        for _ in range(12):
            circle(hx + rng.uniform(-26, 26), hy + rng.uniform(-26, 26),
                   rng.uniform(2, 5), FLOUR, rng.uniform(0.5, 0.95))


def downsample():
    """Box-downsample SSx to 1024x1024, return raw RGB rows."""
    out = bytearray(W * W * 3)
    area = SS * SS
    for y in range(W):
        row0 = (y * SS) * S * 3
        for x in range(W):
            i = (y * W + x) * 3
            base = row0 + x * SS * 3
            r = g = b = 0
            for dy in range(SS):
                k = base + dy * S * 3
                for dx in range(SS):
                    j = k + dx * 3
                    r += buf[j]
                    g += buf[j + 1]
                    b += buf[j + 2]
            out[i] = r // area
            out[i + 1] = g // area
            out[i + 2] = b // area
    return out


def write_png(path, rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(W):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    render()
    write_png(os.path.join(out_dir, "entry.png"), downsample())


if __name__ == "__main__":
    main()
