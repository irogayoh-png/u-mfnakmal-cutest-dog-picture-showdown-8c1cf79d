#!/usr/bin/env python3
"""Cutest Dog Picture Showdown - procedural cute-dog portrait, stdlib only.

One program, two scenes (MODE=aman | gahar, default gahar): a golden
retriever puppy drawn entirely from vector shapes rasterised into a
1024x1024 RGB buffer, encoded as PNG with zlib. No external images,
no model calls, no network. Output: /output/entry.png (or
$MAKEFUN_OUTPUT_DIR/entry.png).
"""
import math
import os
import random
import struct
import zlib

W = H = 1024

# --- palette ---------------------------------------------------------------
GOLD = (222, 158, 66)
GOLD_D = (196, 128, 44)
GOLD_L = (242, 194, 120)
CREAM = (251, 227, 184)
CREAM_L = (253, 240, 210)
BROWN = (138, 90, 43)
BROWN_D = (96, 58, 26)
DARK = (58, 35, 23)
PINK = (244, 143, 158)
PINK_L = (250, 178, 190)
PINK_D = (226, 110, 130)
WHITE = (255, 255, 255)
SKY_T = (176, 222, 255)
SKY_B = (255, 243, 214)
GRASS = (124, 196, 106)
GRASS_D = (96, 168, 82)
WALL_T = (255, 232, 194)
WALL_B = (255, 214, 158)
WOOD = (200, 155, 106)
BASKET = (176, 120, 66)
BASKET_D = (140, 92, 46)
RED = (214, 69, 65)


class Canvas:
    def __init__(self):
        self.px = bytearray(W * H * 3)

    def _span(self, y, x0, x1, rgb):
        if y < 0 or y >= H:
            return
        x0 = max(0, int(x0))
        x1 = min(W - 1, int(x1))
        if x1 < x0:
            return
        r, g, b = rgb
        base = (y * W + x0) * 3
        n = x1 - x0 + 1
        self.px[base:base + n * 3] = bytes((r, g, b)) * n

    def vgrad(self, top, bot):
        for y in range(H):
            t = y / (H - 1)
            rgb = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            self._span(y, 0, W - 1, rgb)

    def hgrad_band(self, y0, y1, left, right):
        for y in range(max(0, y0), min(H, y1)):
            for x in range(0, W, 64):
                t = x / (W - 1)
                rgb = tuple(int(left[i] + (right[i] - left[i]) * t)
                            for i in range(3))
                self._span(y, x, min(W - 1, x + 63), rgb)

    def ellipse(self, cx, cy, rx, ry, rgb):
        rx = float(rx)
        ry = float(ry)
        for y in range(max(0, int(cy - ry)), min(H, int(cy + ry) + 1)):
            dy = (y - cy) / ry
            if abs(dy) >= 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy)
            self._span(y, cx - dx, cx + dx, rgb)

    def circle(self, cx, cy, r, rgb):
        self.ellipse(cx, cy, r, r, rgb)

    def blend_ellipse(self, cx, cy, rx, ry, rgb, alpha):
        """Soft translucent ellipse (alpha 0..1), per-pixel blend."""
        for y in range(max(0, int(cy - ry)), min(H, int(cy + ry) + 1)):
            dy = (y - cy) / ry
            if abs(dy) >= 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy)
            x0 = max(0, int(cx - dx))
            x1 = min(W - 1, int(cx + dx))
            for x in range(x0, x1 + 1):
                i = (y * W + x) * 3
                for c in range(3):
                    self.px[i + c] = int(self.px[i + c] * (1 - alpha)
                                         + rgb[c] * alpha)

    def poly(self, pts, rgb):
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0, y1 = max(0, int(min(ys))), min(H - 1, int(max(ys)))
        n = len(pts)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if (yy1 <= y < yy2) or (yy2 <= y < yy1):
                    xs.append(x1 + (y - yy1) * (x2 - x1) / (yy2 - yy1))
            if len(xs) < 2:
                continue
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                self._span(y, xs[k], xs[k + 1], rgb)

    def rellipse(self, cx, cy, rx, ry, ang_deg, rgb):
        a = math.radians(ang_deg)
        ca, sa = math.cos(a), math.sin(a)
        pts = []
        for k in range(48):
            t = 2 * math.pi * k / 48
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
        self.poly(pts, rgb)

    def rrect(self, x0, y0, x1, y1, r, rgb):
        if r <= 0:
            for y in range(max(0, int(y0)), min(H, int(y1))):
                self._span(y, x0, x1, rgb)
            return
        self.poly([(x0 + r, y0), (x1 - r, y0), (x1, y0 + r), (x1, y1 - r),
                   (x1 - r, y1), (x0 + r, y1), (x0, y1 - r), (x0, y0 + r)],
                  rgb)
        self.ellipse(x0 + r, y0 + r, r, r, rgb)
        self.ellipse(x1 - r, y0 + r, r, r, rgb)
        self.ellipse(x0 + r, y1 - r, r, r, rgb)
        self.ellipse(x1 - r, y1 - r, r, r, rgb)

    def curve(self, p0, p1, p2, width, rgb, steps=40):
        """Thick quadratic bezier stamped with circles."""
        for k in range(steps + 1):
            t = k / steps
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
            self.circle(x, y, width, rgb)

    def speckle(self, cx, cy, rx, ry, colors, count, seed, rmin=1, rmax=2):
        rng = random.Random(seed)
        for _ in range(count):
            t = rng.random() * 2 * math.pi
            rr = math.sqrt(rng.random())
            x = cx + rr * math.cos(t) * rx
            y = cy + rr * math.sin(t) * ry
            self.circle(x, y, rng.randint(rmin, rmax), rng.choice(colors))

    def save_png(self, path):
        raw = bytearray()
        for y in range(H):
            raw.append(0)
            raw += self.px[y * W * 3:(y + 1) * W * 3]
        comp = zlib.compress(bytes(raw), 6)

        def chunk(typ, data):
            return (struct.pack(">I", len(data)) + typ + data +
                    struct.pack(">I", zlib.crc32(typ + data) & 0xffffffff))

        png = (b"\x89PNG\r\n\x1a\n" +
               chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
               chunk(b"IDAT", comp) + chunk(b"IEND", b""))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(png)
        return len(png)


# --- the puppy --------------------------------------------------------------
def draw_puppy(cv, cx, cy, s, tilt=0.0, tongue_side=0, ear_flop=0,
               bandana=False):
    """Front-facing golden puppy. (cx, cy) = head centre, s = scale (~1.0).
    tilt: fake head-tilt in degrees (asymmetric ears/eyes)."""
    t = math.radians(tilt)
    dx = math.sin(t) * 26 * s
    # soft ground shadow is drawn by the scene; here only the dog.
    # --- ears: long and floppy, hugging the sides of the head
    cv.rellipse(cx - 252 * s + dx, cy + 55 * s, 88 * s, 190 * s, -38, BROWN)
    cv.rellipse(cx + 252 * s - dx, cy + 55 * s, 88 * s, 190 * s, 38, BROWN)
    cv.rellipse(cx - 244 * s + dx, cy + 70 * s, 56 * s, 148 * s, -38,
                BROWN_D)
    # right ear flops a little further over the eye when ear_flop set
    flop = ear_flop * 26 * s
    cv.rellipse(cx + 240 * s - dx, cy + 64 * s + flop, 56 * s, 156 * s, 38,
                BROWN_D)
    # --- chest / shoulders ---
    cv.ellipse(cx, cy + 330 * s, 300 * s, 210 * s, GOLD)
    cv.ellipse(cx, cy + 360 * s, 205 * s, 150 * s, CREAM)
    # --- head ---
    cv.ellipse(cx, cy, 292 * s, 262 * s, GOLD)
    cv.ellipse(cx - 150 * s, cy + 108 * s, 128 * s, 105 * s, GOLD)
    cv.ellipse(cx + 150 * s, cy + 108 * s, 128 * s, 105 * s, GOLD)
    # forehead tuft
    cv.ellipse(cx - 60 * s, cy - 218 * s, 70 * s, 46 * s, GOLD_L)
    cv.ellipse(cx + 55 * s, cy - 224 * s, 64 * s, 42 * s, GOLD_L)
    cv.ellipse(cx, cy - 238 * s, 52 * s, 36 * s, GOLD_L)
    # light fur speckle, forehead tuft only (keeps the face clean)
    cv.speckle(cx, cy - 215 * s, 110 * s, 42 * s,
               [GOLD_L, (232, 176, 92)], 320, seed=7)
    # --- muzzle ---
    cv.ellipse(cx - 88 * s, cy + 118 * s, 118 * s, 92 * s, CREAM)
    cv.ellipse(cx + 88 * s, cy + 118 * s, 118 * s, 92 * s, CREAM)
    cv.ellipse(cx, cy + 128 * s, 120 * s, 84 * s, CREAM_L)
    # --- eyes: big, glossy, looking slightly up ---
    for side in (-1, 1):
        ex = cx + side * 128 * s
        ey = cy - 58 * s + (side * -dx * 0.25)
        cv.ellipse(ex, ey, 40 * s, 48 * s, (255, 255, 255))
        cv.ellipse(ex, ey + 4 * s, 33 * s, 41 * s, (52, 32, 20))
        cv.circle(ex - 12 * s, ey - 16 * s, 12 * s, WHITE)
        cv.circle(ex + 11 * s, ey + 12 * s, 5 * s, WHITE)
        # cream brow above
        cv.rellipse(ex, ey - 62 * s, 46 * s, 14 * s, side * -8, CREAM_L)
    # --- blush ---
    cv.blend_ellipse(cx - 205 * s, cy + 62 * s, 52 * s, 30 * s, PINK, 0.45)
    cv.blend_ellipse(cx + 205 * s, cy + 62 * s, 52 * s, 30 * s, PINK, 0.45)
    # --- nose: rounded triangle, point down ---
    cv.poly([(cx - 62 * s, cy + 50 * s), (cx + 62 * s, cy + 50 * s),
             (cx, cy + 116 * s)], DARK)
    cv.circle(cx, cy + 104 * s, 26 * s, DARK)
    cv.ellipse(cx - 20 * s, cy + 64 * s, 20 * s, 10 * s, (110, 82, 66))
    cv.circle(cx - 34 * s, cy + 92 * s, 6 * s, (30, 18, 12))
    cv.circle(cx + 34 * s, cy + 92 * s, 6 * s, (30, 18, 12))
    # --- mouth: open happy smile + tongue ---
    cv.curve((cx - 118 * s, cy + 128 * s), (cx, cy + 168 * s),
             (cx + 118 * s, cy + 128 * s), 7 * s, DARK)
    mx = cx + tongue_side * 34 * s
    cv.ellipse(mx, cy + 208 * s, 62 * s, 74 * s, PINK_D)
    cv.rrect(mx - 56 * s, cy + 158 * s, mx + 56 * s, cy + 218 * s, 26 * s,
             PINK)
    cv.ellipse(mx, cy + 214 * s, 50 * s, 34 * s, PINK_L)
    cv.curve((mx, cy + 176 * s), (mx, cy + 214 * s), (mx, cy + 246 * s),
             4 * s, PINK_D)
    # --- paws on chest ---
    for side in (-1, 1):
        px = cx + side * 150 * s
        py = cy + 452 * s
        cv.ellipse(px, py, 92 * s, 58 * s, CREAM)
        cv.ellipse(px, py - 6 * s, 74 * s, 44 * s, CREAM_L)
        for k in range(3):
            cv.curve((px - 34 * s + k * 34 * s, py - 34 * s),
                     (px - 34 * s + k * 34 * s, py - 14 * s),
                     (px - 34 * s + k * 34 * s, py + 2 * s), 3 * s, GOLD_D)
    # --- bandana ---
    if bandana:
        cv.poly([(cx - 150 * s, cy + 268 * s), (cx + 150 * s, cy + 268 * s),
                 (cx, cy + 392 * s)], RED)
        cv.circle(cx, cy + 268 * s, 26 * s, (178, 52, 50))
        cv.circle(cx - 96 * s, cy + 300 * s, 9 * s, WHITE)
        cv.circle(cx + 88 * s, cy + 322 * s, 9 * s, WHITE)
        cv.circle(cx + 10 * s, cy + 348 * s, 7 * s, WHITE)


# --- scenes -----------------------------------------------------------------
def scene_aman(cv):
    """AMAN: simple bright portrait - puppy in a sunny meadow, one clear
    subject, nothing distracting."""
    cv.vgrad(SKY_T, SKY_B)
    # sun with rays
    for k in range(12):
        a = math.radians(k * 30)
        x1 = 150 + math.cos(a) * 62
        y1 = 130 + math.sin(a) * 62
        x2 = 150 + math.cos(a) * 104
        y2 = 130 + math.sin(a) * 104
        cv.poly([(x1 - 8, y1 - 8), (x1 + 8, y1 + 8),
                 (x2 + 5, y2 + 5), (x2 - 5, y2 - 5)], (255, 214, 92))
    cv.circle(150, 130, 58, (255, 217, 77))
    cv.circle(132, 114, 20, (255, 232, 150))
    # soft clouds
    for (cx, cy, r) in [(820, 150, 70), (880, 170, 52), (760, 168, 46),
                        (180, 300, 54), (240, 316, 40)]:
        cv.blend_ellipse(cx, cy, r, r * 0.55, WHITE, 0.92)
    # distant hills + grass
    cv.ellipse(180, 900, 420, 170, (140, 205, 120))
    cv.ellipse(880, 920, 460, 180, (120, 195, 110))
    cv.rrect(0, 830, W, H, 0, GRASS)
    cv.ellipse(512, 1000, 620, 130, GRASS_D)
    # daisies
    for (dx, dy, s) in [(120, 900, 1.0), (905, 880, 0.85), (830, 950, 0.7)]:
        for k in range(6):
            a = math.radians(k * 60)
            cv.ellipse(dx + math.cos(a) * 16 * s, dy + math.sin(a) * 16 * s,
                       11 * s, 11 * s, WHITE)
        cv.circle(dx, dy, 9 * s, (255, 205, 60))
    # ground shadow + puppy, big and centred
    cv.blend_ellipse(512, 905, 330, 52, (60, 90, 50), 0.30)
    draw_puppy(cv, 512, 480, 1.0, tilt=0, tongue_side=0)
    # warm rim light on the fur, top right
    cv.blend_ellipse(700, 330, 200, 240, (255, 220, 150), 0.10)


def scene_gahar(cv):
    """GAHAR: fresh idea - puppy peeking out of a laundry basket, head
    tilted, one ear flopped, red bandana, soap bubbles in warm light."""
    cv.vgrad(WALL_T, WALL_B)
    # soft window light, top left (subtle, no hard discs)
    cv.blend_ellipse(210, 180, 320, 250, (255, 248, 225), 0.22)
    # floor
    cv.rrect(0, 800, W, H, 0, WOOD)
    cv.hgrad_band(800, 830, (214, 170, 118), (186, 140, 92))
    # soap bubbles, small and light
    for (bx, by, br, a) in [(150, 240, 34, 0.22), (880, 210, 42, 0.22),
                            (830, 380, 26, 0.20), (120, 470, 22, 0.18),
                            (905, 520, 20, 0.18)]:
        cv.blend_ellipse(bx, by, br, br, (200, 225, 255), a)
        cv.circle(bx - br * 0.35, by - br * 0.4, br * 0.22, WHITE)
    # basket back: interior shadow behind the puppy
    cv.rrect(150, 800, 874, 900, 42, (120, 78, 38))
    # puppy, head tilted, tongue to the side (tongue + bandana fully visible)
    draw_puppy(cv, 512, 360, 0.98, tilt=7, tongue_side=1, ear_flop=1,
               bandana=True)
    # basket front, drawn AFTER the puppy: puppy sits IN the basket,
    # paws resting just above the rim
    cv.rrect(150, 856, 874, 1010, 42, BASKET)
    for y in range(890, 1000, 46):
        cv._span(y, 150, 874, BASKET_D)
        cv._span(y + 6, 150, 874, (196, 142, 84))
    for x in range(190, 860, 62):
        cv.poly([(x, 856), (x + 26, 856), (x + 18, 1010), (x - 8, 1010)],
                BASKET_D)
    cv.ellipse(512, 862, 372, 54, (198, 144, 86))
    cv.ellipse(512, 852, 352, 42, (214, 162, 102))
    cv.ellipse(512, 846, 330, 34, (176, 120, 66))
    # warm rim light
    cv.blend_ellipse(720, 300, 210, 250, (255, 215, 140), 0.10)


SCENES = {"aman": scene_aman, "gahar": scene_gahar}


def main():
    mode = os.environ.get("MODE", "gahar")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    path = os.path.join(out_dir, "entry.png")
    cv = Canvas()
    SCENES.get(mode, scene_gahar)(cv)
    size = cv.save_png(path)
    print(f"mode={mode} wrote {path} {size} bytes {W}x{H}")


if __name__ == "__main__":
    main()
