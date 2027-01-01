"""
Dark Fantasy Knight Runner  -  the game  -  pure Python (tkinter)

Fonts (optional): install Varnyx + Highcrest, or on Windows drop the .ttf files in a
'fonts' folder next to this script. Without them it falls back to a serif font.

Controls:  CLICK / SPACE / UP = jump    DOWN = fast fall    P = pause    L = lightning    R = reflections    I = replay intro    ESC = quit
"""
import math
import random
import time
import tkinter as tk
import tkinter.font as tkfont

W, H = 900, 500
GROUND = 380
FPS = 60
RAIN = 0.7             # rain amount: lower it (0.5) if the game runs slowly, 0 turns it off
FLASH_STRENGTH = 1.0   # screen flash brightness: 0 turns it off, 0.5 is gentle

THIGH, SHIN, TORSO, UPPER, FORE, HEAD_R = 58, 58, 74, 42, 42, 20

STEEL = "#c3cfe0"
STEEL_DIM = "#6f7b90"
STEEL_DARK = "#3b4660"
GOLD = "#ffcc33"
CAPE = "#b01040"
NEON = "#00f0ff"

# Foreground dragon palettes
DRAKE = {"body": "#3a1230", "dark": "#220a1e", "wing": "#6a1c3a", "wing_far": "#3c1024",
         "edge": "#ff5a2a", "edge_far": "#8a2a14", "eye": "#ffe14a", "eye_glow": "#6a4a10"}
WYRM = {"body": "#12203a", "dark": "#0a1226", "wing": "#2a4a8a", "wing_far": "#15284d",
        "edge": "#7df9ff", "edge_far": "#2f6f8a", "eye": "#ff2040", "eye_glow": "#5a0a18"}


def load_local_fonts():
    """Windows: load any .ttf/.otf from a ./fonts folder next to this script (this run only)."""
    import glob, os, sys
    if sys.platform != "win32":
        return
    try:
        import ctypes
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
        for f in glob.glob(os.path.join(folder, "*.[to]tf")):
            ctypes.windll.gdi32.AddFontResourceExW(f, 0x10, 0)   # FR_PRIVATE
    except Exception:
        pass


def pick_font(root, want, fallback):
    """Use `want` if it is installed, otherwise `fallback`. Returns (family, found)."""
    try:
        names = {n.lower() for n in tkfont.families(root)}
    except Exception:
        return fallback, False
    return (want, True) if want.lower() in names else (fallback, False)


def flatten(seq):
    for v in seq:
        if isinstance(v, (tuple, list)):
            yield from flatten(v)
        else:
            yield v


class FastCanvas(tk.Canvas):
    """Canvas that can tag new items and remember them, so we never have to read them back from Tk."""
    tag = None    # tags given to every new item
    tint = None   # colour swaps for new items
    log = None    # list collecting (id, kind, args, options)

    def _create(self, kind, args, kw):
        if self.tint:
            for key in ("fill", "outline"):
                if key in kw:
                    kw[key] = self.tint.get(kw[key], kw[key])
        if self.tag:
            kw["tags"] = self.tag
        item = super()._create(kind, args, kw)
        if self.log is not None:
            self.log.append((item, kind, args, kw))
        return item


class Knight:
    def __init__(self, root):
        self.root = root
        self.c = FastCanvas(root, width=W, height=H, bg="#0a0a1a", highlightthickness=0)
        self.c.pack()
        self.title_fam, self.title_ok = pick_font(root, "Highcrest", "Times")   # big titles
        self.body_fam, self.body_ok = pick_font(root, "Varnyx", "Times")        # small text
        self.ghosts, self.rings = [], []
        self.shake = self.land_t = 0
        self.sw = -0.62
        self.phase = 0.0
        self.speed = 1.0
        self.scroll = 0.0
        self.paused = False
        self.t = 0
        self.wet_cache = {}
        self.dust = []
        self.trail = []
        self.stars = [(random.randint(0, W), random.randint(0, 250), random.random() * 2 + 0.5)
                      for _ in range(70)]
        self.peaks = [(i * 180 - 100, random.randint(70, 150)) for i in range(8)]
        self.flash = 0
        self.bolt = None
        self.reflections = True
        # rain: [x, y, depth 0=far..1=near, floor height where it lands]
        self.rain = [[random.uniform(0, W + 150), random.uniform(-H, H), random.random(),
                      random.uniform(GROUND + 3, H - 4)] for _ in range(int(190 * RAIN))]
        self.splashes = []    # [x, y, age]
        self.graves = [(random.randint(0, 1500), random.choice((0, 1, 2))) for _ in range(9)]
        self.bats = [[random.randint(0, W), random.randint(40, 230), random.uniform(0.5, 2.0),
                      random.uniform(0, 6.28)] for _ in range(6)]
        self.ash = [[random.randint(0, W), random.randint(60, GROUND), random.uniform(0.6, 2.2),
                     random.uniform(0, 0.3), random.choice(("#ff9a3c", "#8a7aa8", "#5a4a78"))]
                    for _ in range(55)]

        self.state = "intro"          # intro -> play -> dead -> play ...
        self.jy = self.vy = 0.0       # jump height / vertical velocity
        self.score, self.hi = 0.0, 0
        self.obstacles = []
        self.since, self.next_gap = 0.0, 650
        self.dead_wait = 0
        self.next_kind = None
        self.bgd, self.bgd_cool = None, 120   # background dragon

        self.it = self.chase = 0
        self.pos = {}                      # x position of each cached scenery layer
        self.shook = (0, 0)
        self.torch_log = []
        self.sky_flash = None
        self.last, self.acc = time.perf_counter(), 0.0
        root.bind("<i>", self.replay_intro)
        root.bind("<Button-1>", self.on_action)
        root.bind("<space>", self.on_action)
        root.bind("<Up>", self.on_action)
        root.bind("<Down>", self.on_down)
        root.bind("<p>", self.on_pause)
        root.bind("<r>", lambda e: setattr(self, "reflections", not self.reflections))
        root.bind("<l>", lambda e: None if self.paused else self.strike())
        root.bind("<Escape>", lambda e: root.destroy())
        self.loop()

    # ---------- pose math ----------
    @staticmethod
    def pt(x, y, ang, length):
        """Point `length` away from (x, y); ang=0 is straight down, + is forward."""
        return x + length * math.sin(ang), y + length * math.cos(ang)

    @staticmethod
    def foot_pts(fx, fy, a):
        """Heel and toe sole points of a boot rotated by `a` (+ = toe down)."""
        ca, sa = math.cos(a), math.sin(a)
        return ((fx - 8 * ca - 9 * sa, fy - 8 * sa + 9 * ca),
                (fx + 22 * ca - 9 * sa, fy + 22 * sa + 9 * ca))

    def leg_a(self, ph):
        """Running-cycle leg angles: (thigh, knee, foot)."""
        return (math.sin(ph) + 0.05,
                0.2 + 1.4 * max(0.0, math.cos(ph)) ** 1.15,
                0.55 * max(0.0, math.cos(ph)) + 0.6 * max(0.0, -math.sin(ph)))

    def arm_a(self, ph):
        """Running-cycle arm angles: (upper arm, elbow bend)."""
        return (-1.05 * math.sin(ph), 1.45 - 0.45 * math.sin(ph))

    def leg_build(self, hx, hy, a):
        thigh, knee, fa = a
        k = self.pt(hx, hy, thigh, THIGH)
        f = self.pt(*k, thigh - knee, SHIN)
        return [(hx, hy), k, f, fa]

    def arm_build(self, sx, sy, a):
        up, bend = a
        e = self.pt(sx, sy, up, UPPER)
        h = self.pt(*e, up + bend, FORE)
        return [(sx, sy), e, h]

    @staticmethod
    def lerp(a, b, t):
        return tuple(x + (y - x) * t for x, y in zip(a, b))

    def lowest(self, legs):
        lo = 0.0
        for a in legs:
            lg = self.leg_build(0, 0, a)
            heel, toe = self.foot_pts(lg[2][0], lg[2][1], lg[3])
            lo = max(lo, heel[1], toe[1])
        return lo

    def air_angles(self):
        """Jump arc: push-off stride -> knee tuck + sword raised -> slashing dive."""
        vy = self.vy
        if vy >= 0:
            p = 1 - min(1.0, vy / 16.5)            # 0 at takeoff, 1 at apex
            fl = (0.5 + 0.9 * p, 0.3 + 1.5 * p, 0.3 + 0.4 * p)
            bl = (-0.5 - 0.4 * p, 0.15 + 0.5 * p, 0.7)
            fa = (0.9 + 0.9 * p, 0.9 + 0.5 * p)    # sword arm (upper, bend)
            ba = (-1.0 - 0.3 * p, 0.8)
            return fl, bl, fa, ba, 0.12 + 0.2 * p, -1.5 + 0.5 * p
        q = min(1.0, -vy / 16.0)                    # 0 at apex, 1 at landing
        fl = (1.4 - 1.1 * q, 1.8 - 1.5 * q, 0.7 - 0.7 * q)
        bl = (-0.9 + 0.8 * q, 0.65 - 0.2 * q, 0.7 - 0.5 * q)
        fa = (1.8 - 1.4 * q, 1.4 - 0.2 * q)
        ba = (-1.3 + 0.9 * q, 0.8)
        return fl, bl, fa, ba, 0.32 + 0.1 * q, -1.0 + 1.5 * q   # blade sweeps down in a slash

    def pose(self):
        ph = self.phase
        lean = 0.30 + 0.04 * math.sin(2 * ph)
        legs = [self.leg_a(ph), self.leg_a(ph + math.pi)]
        arms = [self.arm_a(ph + math.pi), self.arm_a(ph)]      # [back, front]
        target = -0.62 + 0.18 * math.sin(ph * 2)               # sword angle
        lo_run = self.lowest(legs)
        if self.jy > 0.5:
            fl, bl, fa, ba, lean, target = self.air_angles()
            legs, arms = [fl, bl], [ba, fa]
            hy = GROUND - lo_run - self.jy
        elif self.land_t > 0:                                   # landing crouch
            d = (self.land_t / 9) ** 0.7
            legs = [self.lerp(legs[0], (0.95, 1.6, 0.0), d), self.lerp(legs[1], (0.3, 1.5, 0.35), d)]
            arms = [self.lerp(arms[0], (-0.5, 1.0), d), self.lerp(arms[1], (0.5, 1.3), d)]
            lean += (0.52 - lean) * d
            hy = GROUND - self.lowest(legs)
        else:
            hy = GROUND - lo_run
        self.sw += (target - self.sw) * 0.45
        hx = 330
        ux, uy = math.sin(lean), -math.cos(lean)
        sx, sy = hx + TORSO * ux, hy + TORSO * uy
        hd = HEAD_R + 8
        head = (sx + hd * ux, sy + hd * uy + 1.5 * math.sin(2 * ph))
        return {
            "hip": (hx, hy), "sh": (sx, sy), "head": head,
            "u": (ux, uy), "n": (-uy, ux), "sword": self.sw,
            "legs": [self.leg_build(hx, hy, legs[0]), self.leg_build(hx, hy, legs[1])],
            "arms": [self.arm_build(sx, sy, arms[0]), self.arm_build(sx, sy, arms[1])],
        }

    # ---------- armor drawing ----------
    def seg(self, a, b, w0, w1, fill, edge, hi=None):
        """Tapered, rounded limb segment from a to b (w0, w1 are half-widths)."""
        c = self.c
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L
        c.create_oval(a[0] - w0, a[1] - w0, a[0] + w0, a[1] + w0, fill=fill, outline=edge, width=2)
        c.create_oval(b[0] - w1, b[1] - w1, b[0] + w1, b[1] + w1, fill=fill, outline=edge, width=2)
        q = (a[0] + nx * w0, a[1] + ny * w0, b[0] + nx * w1, b[1] + ny * w1,
             b[0] - nx * w1, b[1] - ny * w1, a[0] - nx * w0, a[1] - ny * w0)
        c.create_polygon(*q, fill=fill, outline="")
        c.create_line(q[0], q[1], q[2], q[3], fill=edge, width=2)
        c.create_line(q[4], q[5], q[6], q[7], fill=edge, width=2)
        if hi:
            c.create_line(a[0] + nx * w0 * 0.45, a[1] + ny * w0 * 0.45,
                          b[0] + nx * w1 * 0.45, b[1] + ny * w1 * 0.45, fill=hi, width=2)

    def band(self, a, b, t, w, col):
        """Decorative ring across a limb at fraction t."""
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L
        mx, my = a[0] + dx * t, a[1] + dy * t
        self.c.create_line(mx + nx * w, my + ny * w, mx - nx * w, my - ny * w,
                           fill=col, width=3, capstyle="round")

    def palette(self, dim):
        if dim:
            return STEEL_DIM, "#2a3144", "#8fa0b8", "#9c7a22"
        return STEEL, STEEL_DARK, "#f2f7ff", GOLD

    def draw_leg(self, lg, dim):
        c = self.c
        steel, edge, hi, gold = self.palette(dim)
        h, k, f, fa = lg
        # Padded undersuit
        self.seg(h, k, 11.5, 9, "#2a1030", "#0d0916")
        self.seg(k, f, 9, 7, "#2a1030", "#0d0916")
        # Cuisse (thigh) and greave (shin) plates
        self.seg(h, k, 9.5, 7, steel, edge, hi)
        self.band(h, k, 0.6, 8, gold)
        self.seg(k, f, 7.5, 5.5, steel, edge, hi)
        self.band(k, f, 0.3, 6.5, gold)
        self.band(k, f, 0.85, 5.5, gold)
        # Knee cop with spike
        c.create_polygon(k[0] + 4, k[1] - 6, k[0] + 15, k[1] + 1, k[0] + 4, k[1] + 6,
                         fill=gold, outline=edge, width=2)
        c.create_oval(k[0] - 8.5, k[1] - 8.5, k[0] + 8.5, k[1] + 8.5, fill=steel, outline=edge, width=2)
        c.create_oval(k[0] - 4, k[1] - 4, k[0] + 4, k[1] + 4, fill=gold, outline=edge)
        # Pointed sabaton (boot), rotated with the foot
        ca, sa = math.cos(fa), math.sin(fa)

        def R(lx, ly):
            return (f[0] + lx * ca - ly * sa, f[1] + lx * sa + ly * ca)

        boot = [R(-7, -9), R(7, -9), R(10, -1), R(22, 5), R(22, 9), R(-8, 9), R(-10, 0)]
        c.create_polygon(*[v for q in boot for v in q], fill=steel, outline=edge, width=2)
        c.create_line(*R(-8, 9), *R(22, 9), fill="#0d0916", width=3)
        c.create_line(*R(-7, -3), *R(10, -3), fill=gold, width=3)

    def tasset(self, lg, dim):
        """Hip plate that swings with the thigh."""
        steel, edge, hi, gold = self.palette(dim)
        h, k = lg[0], lg[1]
        ang = 0.6 * math.atan2(k[0] - h[0], k[1] - h[1])
        tip = self.pt(h[0], h[1], ang, 32)
        self.seg(h, tip, 11, 8, steel, gold, hi)

    def fist(self, h, dim=False):
        c = self.c
        steel, edge, hi, gold = self.palette(dim)
        x, y = h
        c.create_oval(x - 8, y - 8, x + 8, y + 8, fill=steel, outline=edge, width=2)
        for dy in (-4, 0, 4):
            c.create_line(x - 1, y + dy, x + 6, y + dy, fill=edge, width=2)
        c.create_oval(x - 5, y - 5, x + 1, y + 1, fill=gold, outline=edge)

    def draw_arm(self, ar, dim, hand=True):
        c = self.c
        steel, edge, hi, gold = self.palette(dim)
        s, e, h = ar
        self.seg(s, e, 8, 6.5, "#2a1030", "#0d0916")
        self.seg(e, h, 6.5, 5.5, "#2a1030", "#0d0916")
        self.seg(s, e, 6.5, 5, steel, edge, hi)
        self.band(s, e, 0.55, 6, gold)
        self.seg(e, h, 5.5, 4.5, steel, edge, hi)
        self.band(e, h, 0.78, 5, gold)
        c.create_oval(e[0] - 7, e[1] - 7, e[0] + 7, e[1] + 7, fill=steel, outline=edge, width=2)
        c.create_oval(e[0] - 3, e[1] - 3, e[0] + 3, e[1] + 3, fill=gold, outline=edge)
        if hand:
            self.fist(h, dim)

    def pauldron(self, arm, dim):
        c = self.c
        steel, edge, hi, gold = self.palette(dim)
        s, e = arm[0], arm[1]
        dx, dy = e[0] - s[0], e[1] - s[1]
        L = math.hypot(dx, dy) or 1.0
        ux, uy = dx / L, dy / L
        for off, rx, ry in ((16, 10, 8), (9, 12, 10), (0, 15, 12)):  # layered lames
            x, y = s[0] + ux * off, s[1] + uy * off
            c.create_oval(x - rx, y - ry, x + rx, y + ry, fill=steel, outline=edge, width=2)
        x, y = s
        c.create_arc(x - 15, y - 12, x + 15, y + 12, start=25, extent=130,
                     style="arc", outline=gold, width=3)
        c.create_polygon(x - 5, y - 10, x + 1, y - 23, x + 8, y - 10, fill=gold, outline=edge, width=2)

    def torso(self, p):
        c = self.c
        (hx, hy), (sx, sy) = p["hip"], p["sh"]
        dx, dy = sx - hx, sy - hy
        nx, ny = p["n"]

        def P(t, off):  # point along the torso, offset toward the chest (+) or back (-)
            return (hx + dx * t + nx * off, hy + dy * t + ny * off)

        st = ((0.0, 15, 13), (0.3, 13, 11), (0.55, 19, 14), (0.8, 22, 16), (1.0, 14, 15))
        outline = [P(t, f) for t, f, b in st] + [P(t, -b) for t, f, b in reversed(st)]
        c.create_polygon(*[v for q in outline for v in q], smooth=True,
                         fill=STEEL, outline=STEEL_DARK, width=3)
        # Fauld (waist plates)
        for t in (0.1, 0.18, 0.26):
            c.create_line(*P(t, -12), *P(t, 13), fill=STEEL_DARK, width=2)
            c.create_line(*P(t + 0.013, -11), *P(t + 0.013, 12), fill="#f2f7ff", width=1)
        # Chest highlight, neckline trim, emblem, rivets
        c.create_line(*P(0.42, 14), *P(0.62, 18), *P(0.84, 19), fill="#f2f7ff", width=2, smooth=True)
        c.create_line(*P(0.95, -13), *P(0.95, 13), fill=GOLD, width=3)
        ex, ey = P(0.62, 3)
        c.create_polygon(ex, ey - 8, ex + 6, ey, ex, ey + 8, ex - 6, ey,
                         fill=NEON, outline=GOLD, width=2)
        for t in (0.4, 0.75):
            ox, oy = P(t, -10)
            c.create_oval(ox - 2, oy - 2, ox + 2, oy + 2, fill=GOLD, outline=STEEL_DARK)
        # Belt and buckle
        c.create_line(*P(0.05, -15), *P(0.05, 17), fill=GOLD, width=7)
        bx, by = P(0.05, 9)
        c.create_oval(bx - 5, by - 5, bx + 5, by + 5, fill="#e03060", outline=STEEL_DARK, width=2)

    def helmet(self, p):
        c = self.c
        x, y = p["head"]
        R = HEAD_R
        (sx, sy), (ux, uy), (nx, ny) = p["sh"], p["u"], p["n"]
        t = self.t
        # Gorget (neck guard) connecting helmet to shoulders
        hx, hy = x - ux * 5, y - uy * 5
        g = (sx + nx * 12, sy + ny * 12, hx + nx * 11, hy + ny * 11,
             hx - nx * 11, hy - ny * 11, sx - nx * 12, sy - ny * 12)
        c.create_polygon(*g, fill=STEEL, outline=STEEL_DARK, width=2)
        for f in (0.35, 0.7):
            mx, my = sx + (hx - sx) * f, sy + (hy - sy) * f
            c.create_line(mx + nx * 11, my + ny * 11, mx - nx * 11, my - ny * 11, fill=STEEL_DARK, width=2)

        # Plume: three strands streaming back
        k = self.speed ** 0.4
        w = [math.sin(t * 0.35 + i) * 6 * self.speed for i in range(3)]
        for wd, col, ln, i in ((11, "#d81b60", 95, 0), (7, "#ff2e88", 80, 1), (4, "#ff7aa8", 62, 2)):
            c.create_line(x - 2, y - R + 2, x - ln * 0.3 * k, y - R - 16 + w[i],
                          x - ln * 0.65 * k, y - R + 4 + w[(i + 1) % 3], x - ln * k, y - R + 14 + w[i],
                          fill=col, width=wd, smooth=True, capstyle="round")

        # Helmet dome with glow, back neck-guard and faceplate
        c.create_oval(x - R - 6, y - R - 6, x + R + 6, y + R + 6, fill="#2a1038", outline="")
        c.create_polygon(x - R, y, x - R - 4, y + R - 2, x - 4, y + R + 6, x - 2, y,
                         fill="#8fa0b8", outline=STEEL_DARK, width=2)
        c.create_oval(x - R, y - R, x + R, y + R, fill=STEEL, outline=STEEL_DARK, width=3)
        c.create_arc(x - R + 3, y - R + 3, x + R - 3, y + R - 3, start=100, extent=60,
                     style="arc", outline="#f2f7ff", width=2)
        c.create_polygon(x + 3, y - 10, x + R, y - 10, x + R + 4, y + 4, x + R - 1, y + R - 3,
                         x + 5, y + R + 1, x + 3, y + 6, fill="#aab8cc", outline=STEEL_DARK, width=2)
        # Crest ridge (gold) and brow trim
        c.create_arc(x - R, y - R, x + R, y + R, start=30, extent=130, style="arc", outline=GOLD, width=3)
        c.create_line(x + 3, y - 10, x + R, y - 10, fill=GOLD, width=3)
        # Visor slit, cross-bar and breathing holes
        c.create_polygon(x + 5, y - 7, x + R + 2, y - 7, x + R + 2, y - 0, x + 5, y - 0, fill="#05020a", outline="")
        c.create_line(x + 6, y - 3, x + R + 1, y - 3, fill=NEON, width=3)
        c.create_line(x + R - 6, y - 10, x + R - 6, y + R, fill=STEEL_DARK, width=2)
        for i in range(3):
            c.create_oval(x + R - 3, y + 6 + i * 4, x + R - 1, y + 8 + i * 4, fill="#05020a", outline="")
        c.create_oval(x - 8, y - 4, x - 4, y, fill=GOLD, outline=STEEL_DARK)  # side rivet

    # ---------- dark fantasy world ----------
    @staticmethod
    def rgb(r, g, b):
        return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in (r, g, b))

    def sky(self, y):
        t = min(1.0, y / GROUND)
        f = self.flash * 9  # lightning flash brightens the sky
        return (8 + 66 * t ** 1.5 + f, 5 + 10 * t + f, 22 + 26 * t + f * 1.4)

    # ---------- lightning ----------
    @staticmethod
    def jagged(a, b, rough, depth):
        """Fractal path from a to b: keep splitting each segment and kicking the midpoint sideways."""
        pts = [a, b]
        for _ in range(depth):
            out = [pts[0]]
            for p, q in zip(pts, pts[1:]):
                dx, dy = q[0] - p[0], q[1] - p[1]
                off = random.uniform(-rough, rough)
                out += [((p[0] + q[0]) / 2 - dy * off, (p[1] + q[1]) / 2 + dx * off), q]
            pts = out
            rough *= 0.85
        return pts

    def strike(self, x=None):
        """Start a new bolt: main channel, forks, and a flickering series of return strokes."""
        x = random.uniform(80, W - 80) if x is None else x
        main = self.jagged((x + random.uniform(-130, 130), -10), (x, GROUND - 18), 0.24, 6)
        forks = []
        for _ in range(random.randint(4, 7)):
            i = random.randint(8, len(main) - 30)
            sx, sy = main[i]
            length = random.uniform(40, 150) * (1 - 0.5 * i / len(main))
            ang = random.choice((-1, 1)) * random.uniform(0.4, 1.2)   # from straight down
            end = (sx + length * math.sin(ang), min(GROUND - 30, sy + length * math.cos(ang)))
            path = self.jagged((sx, sy), end, 0.28, 5)
            forks.append((i, path))
            if random.random() < 0.5:                                  # twig off the fork
                tx, ty = path[len(path) // 2]
                end = (tx + random.uniform(-45, 45), ty + random.uniform(15, 45))
                forks.append((i, self.jagged((tx, ty), end, 0.3, 4)))
        # brightness per frame: faint leader, main flash, then 1-3 re-strikes
        frames = [0.15, 0.2, 0.25, 0.3, 1.0, 0.9, 0.5, 0.2, 0.08]
        for _ in range(random.randint(1, 3)):
            p = random.uniform(0.55, 0.9)
            frames += [p, p * 0.55, p * 0.25, 0.07]
        frames += [0.14, 0.09, 0.05, 0.02]                              # afterglow
        self.bolt = {"x": x, "main": main, "forks": forks, "frames": frames, "age": 0}
        self.flash = 0

    def update_lightning(self):
        b = self.bolt
        if b:
            b["age"] += 1
            if b["age"] >= len(b["frames"]):
                self.bolt, self.flash = None, 0
                return
            # the sky stays dark while the faint leader is still feeling its way down
            self.flash = 0 if b["age"] < 4 else 9 * b["frames"][b["age"]] * FLASH_STRENGTH
        elif random.random() < 0.004:
            self.strike()

    def glow_line(self, pts, width, color, power):
        """A line blended into the sky behind it (tkinter has no transparency)."""
        for i in range(0, len(pts) - 1, 8):
            part = pts[i:i + 9]
            bg = self.sky(max(0, part[len(part) // 2][1]))
            col = self.rgb(*[bg[j] + (color[j] - bg[j]) * power for j in range(3)])
            self.c.create_line(*[v for q in part for v in q], fill=col, width=width,
                               capstyle="round", joinstyle="round")

    def draw_lightning(self):
        b = self.bolt
        if not b:
            return
        age, main = b["age"], b["main"]
        power = b["frames"][age]
        reach = len(main) if age >= 4 else max(2, len(main) * (age + 1) // 5)   # leader grows downward
        paths = [(main[:reach], 1.0)]
        if age < 11:   # forks only light up for the first stroke
            paths += [(path, 0.55) for i, path in b["forks"] if i < reach]
        # wide dim halo first, then tighter and hotter, white core last
        for width, color, alpha in ((17, (90, 60, 190), 0.30), (9, (130, 110, 255), 0.55),
                                    (4, (175, 200, 255), 0.9), (1.6, (255, 255, 255), 1.0)):
            for pts, scale in paths:
                self.glow_line(pts, max(1, width * scale), color,
                               min(1.0, power * alpha * (0.5 + scale / 2)))

    def cloud_colour(self, x, y):
        """Clouds light up from inside, brightest near the bolt."""
        b = self.bolt
        lit = 0.0
        if b and self.flash:
            near = min(math.hypot(x - px, (y - py) * 2) for px, py in b["main"][::8])
            lit = (self.flash / 9) * max(0.15, 1 - near / 380)
        return self.rgb(21 + 105 * lit, 10 + 85 * lit, 38 + 165 * lit)

    def lightning_reflection(self):
        """Broken glints on the wet cobblestones under the strike."""
        b = self.bolt
        if not b or b["age"] < 4:
            return
        p = b["frames"][b["age"]]
        if p < 0.1:
            return
        for i in range(14):
            y = GROUND + 5 + i * 8
            half = (34 - i * 1.6) * p * random.uniform(0.3, 1.0)
            x = b["x"] + random.uniform(-7, 7)
            k = p * (1 - i / 16)
            self.c.create_line(x - half, y, x + half, y, width=2,
                               fill=self.rgb(14 + 160 * k, 9 + 170 * k, 22 + 230 * k))

    # ---------- ray-cast light, reflections ----------
    def marker(self):
        """Invisible item used to remember a place in the drawing order."""
        return self.c.create_line(-9, -9, -9, -9, fill="")

    def lights(self):
        """Every light source in the scene: (x, y, (r, g, b), strength)."""
        out = []
        x0 = (200 - self.scroll) % 520
        for k in range(2):
            out.append((x0 + k * 520, GROUND - 90, (255, 130, 40), 0.85 + 0.15 * math.sin(self.t * 0.5 + k * 2)))
        for o in self.obstacles:
            if o["kind"] == "brazier":
                out.append((o["x"] + o["w"] / 2, GROUND - 55, (255, 140, 50), 1.0))
        if self.bolt and self.flash > 1:
            out.append((self.bolt["x"], 20, (150, 170, 255), min(1.0, self.flash / 9)))
        return out

    def light_pools(self, lights):
        """Coloured light falling on the wet stones."""
        for x, y, col, power in lights:
            if y < 0 or x < -120 or x > W + 120 or y < 100:
                continue
            for rx, ry, a in ((105, 30, 0.07), (70, 20, 0.13), (38, 11, 0.21)):
                fill = self.rgb(*[base + (col[i] - base) * a * power for i, base in enumerate((14, 9, 22))])
                self.c.create_oval(x - rx, GROUND + 14 - ry * 0.4, x + rx, GROUND + 14 + ry * 1.6,
                                   fill=fill, outline="")

    @staticmethod
    def cast(light, pt):
        """Follow the ray from the light through pt until it hits the floor."""
        lx, ly = light
        px, py = pt
        t = (GROUND - ly) / (py - ly) if py - ly > 1 else 3.0   # ray never comes down: cap it
        t = min(t, 3.0)
        height = max(0.0, GROUND - py)
        return lx + (px - lx) * t, GROUND + 5 + height * 0.24

    def ray_shadows(self, p, lights):
        """One shadow of the knight per nearby light, plus one for each obstacle."""
        hx = p["hip"][0]
        near = sorted((l for l in lights if abs(l[0] - hx) < 420), key=lambda l: abs(l[0] - hx))[:2]
        for lx, ly, _, power in near:
            strength = power * (1 - abs(lx - hx) / 480)
            col = self.rgb(*[v * (1 - 0.8 * strength) for v in (16, 11, 26)])
            src = (lx, ly)
            chains = [(lg[:3], 9) for lg in p["legs"]] + [(a, 7) for a in p["arms"]]
            chains += [([p["hip"], p["sh"]], 22), ([p["sh"], p["head"]], 26)]
            for pts, width in chains:
                flat = [v for q in pts for v in self.cast(src, q)]
                self.c.create_line(*flat, fill=col, width=width, capstyle="round", joinstyle="round")
            for o in self.obstacles:
                if abs(lx - o["x"]) > 320 or abs(lx - o["x"] - o["w"] / 2) < 20:
                    continue
                base = GROUND - o["fy"]
                corners = [(o["x"], base), (o["x"], base - o["h"]),
                           (o["x"] + o["w"], base - o["h"]), (o["x"] + o["w"], base)]
                flat = [v for q in corners for v in self.cast(src, q)]
                self.c.create_polygon(*flat, fill=col, outline="")

    def wet_colour(self, col):
        """Darkened, blue-tinted version of a colour, as seen in a wet stone."""
        if col not in self.wet_cache:
            rgb = [int(col[i:i + 2], 16) for i in (1, 3, 5)]
            self.wet_cache[col] = self.rgb(*[b + (v - b) * 0.38 for v, b in zip(rgb, (14, 9, 26))])
        return self.wet_cache[col]

    def reflect(self, entries):
        """Mirror the recorded items in the floor, with water ripple."""
        c = self.c
        made = []
        for _, kind, args, kw in entries:
            if kind not in ("line", "polygon", "oval"):
                continue
            fill = kw.get("fill", "black" if kind == "polygon" else "")
            if not fill or (kind == "line" and float(kw.get("width", 1)) < 3):
                continue                     # tiny details are invisible in the water anyway
            xy = list(flatten(args))
            out = []
            for x, y in zip(xy[::2], xy[1::2]):
                ry = GROUND + 6 + (GROUND - y) * 0.55
                out += [x + math.sin(ry * 0.3 - self.t * 0.25) * (1 + (ry - GROUND) * 0.03), ry]
            if min(out[1::2]) > H:
                continue
            opts = {"fill": self.wet_colour(fill)}
            if kind != "line":
                opts["outline"] = ""
            if kind != "oval":
                opts["width"] = kw.get("width", 1)
                opts["smooth"] = kw.get("smooth", False)
            made.append(getattr(c, "create_" + kind)(*out, **opts))
        return made

    # ---------- rain ----------
    def draw_rain(self, near):
        """Far drops go behind the knight, near drops in front of him."""
        c = self.c
        frozen = self.paused and self.state != "dead"
        lit = self.flash / 9                       # lightning makes the drops glint
        cols = [self.rgb(r + 110 * lit, g + 100 * lit, b + 80 * lit)
                for r, g, b in ((66, 70, 112), (120, 136, 190))]
        col = cols[near]
        for d in self.rain:
            z = d[2]
            if (z > 0.7) != near:
                continue
            vy = 9 + 11 * z
            vx = 2 + 2.5 * z + (self.speed - 1) * 4     # running faster slants the rain
            if not frozen:
                d[0] -= vx
                d[1] += vy
                if d[1] >= d[3] or d[0] < -20:
                    if d[1] >= d[3] and z > 0.35:
                        self.splashes.append([d[0], d[3], 0])
                    d[0], d[1] = random.uniform(0, W + 150), random.uniform(-90, 0)
                    d[3] = random.uniform(GROUND + 3, H - 4)
            c.create_line(d[0], d[1], d[0] + vx * (0.6 + z), d[1] - vy * (0.6 + z),
                          fill=col, width=2 if z > 0.9 else 1)

    def draw_splashes(self):
        c = self.c
        frozen = self.paused and self.state != "dead"
        for sp in self.splashes:
            x, y, age = sp
            if not frozen:
                sp[0] -= 6 * self.speed if self.state != "dead" else 0
                sp[2] += 1
            r = 2 + age * 1.5
            col = self.rgb(130 - age * 10, 150 - age * 12, 210 - age * 16)
            c.create_oval(x - r, y - r * 0.25, x + r, y + r * 0.25, outline=col)
            if age < 3:
                for side in (-1, 1):
                    c.create_line(x, y, x + side * (3 + age * 2), y - 6 + age, fill=col)
        self.splashes = [sp for sp in self.splashes if sp[2] < 9]

    def castle(self, cx, s, col, lit=True):
        c = self.c
        base = GROUND + 4
        # Curtain wall + battlements
        c.create_rectangle(cx - 190 * s, base - 70 * s, cx + 190 * s, base, fill=col, outline="")
        for i in range(-19, 19):
            x = cx + i * 10 * s
            c.create_rectangle(x, base - 82 * s, x + 6 * s, base - 70 * s, fill=col, outline="")
        # Towers: (offset, half-width, height, roof height)
        for off, hw, h, rh in ((-190, 18, 150, 70), (-100, 14, 110, 50), (0, 28, 230, 120),
                               (100, 14, 110, 50), (190, 18, 150, 70)):
            x, top = cx + off * s, base - h * s
            c.create_rectangle(x - hw * s, top, x + hw * s, base, fill=col, outline="")
            c.create_rectangle(x - (hw + 4) * s, top, x + (hw + 4) * s, top + 8 * s, fill=col, outline="")
            c.create_polygon(x - (hw + 6) * s, top, x, top - rh * s, x + (hw + 6) * s, top,
                             fill=col, outline="")
            if lit:  # flickering candle-lit windows
                fl = 0.6 + 0.4 * math.sin(self.t * 0.13 + off)
                glow = self.rgb(255 * fl, 150 * fl, 40 * fl)
                for k in (0.35, 0.6):
                    wy = top + (base - top) * k
                    c.create_rectangle(x - 3 * s, wy, x + 3 * s, wy + 12 * s, fill=glow, outline="")
        # Gate
        c.create_polygon(cx - 20 * s, base, cx - 20 * s, base - 35 * s, cx, base - 52 * s,
                         cx + 20 * s, base - 35 * s, cx + 20 * s, base, fill="#050208", outline="")

    def layer(self, name, x, build):
        """Draw scenery once, then only slide it into place and restack it."""
        c = self.c
        if name not in self.pos:
            c.tag = (name, "keep")
            build(x)
            c.tag = None
        else:
            c.move(name, x - self.pos[name], 0)
            c.tag_raise(name)
        self.pos[name] = x

    def tree(self, x, y, size, depth=5, ang=0.0, w=8):
        sway = 0.03
        nx, ny = x + size * math.sin(ang), y - size * math.cos(ang)
        self.c.create_line(x, y, nx, ny, fill="#07030d", width=w, capstyle="round")
        if depth > 0:
            self.tree(nx, ny, size * 0.74, depth - 1, ang - 0.55 + sway, max(1, w - 1.6))
            self.tree(nx, ny, size * 0.70, depth - 1, ang + 0.48 + sway, max(1, w - 1.6))

    def grave(self, x, kind):
        c, b = self.c, GROUND + 8
        if kind == 0:  # tombstone
            c.create_oval(x - 11, b - 41, x + 11, b - 19, fill="#140c20", outline="#3a2a52", width=2)
            c.create_rectangle(x - 11, b - 30, x + 11, b, fill="#140c20", outline="#3a2a52")
        elif kind == 1:  # cross
            for col, wd in (("#3a2a52", 6), ("#1c1230", 2)):
                c.create_line(x, b, x, b - 46, fill=col, width=wd)
                c.create_line(x - 13, b - 34, x + 13, b - 34, fill=col, width=wd)
        else:  # broken pillar
            c.create_polygon(x - 10, b, x - 10, b - 38, x - 4, b - 30, x + 2, b - 44,
                             x + 10, b - 34, x + 10, b, fill="#140c20", outline="#3a2a52", width=2)

    def background(self):
        c = self.c
        t, sc = self.t, self.scroll

        # Sky (recoloured only when lightning changes it)
        step = GROUND // 25

        def sky_build(_):
            for i in range(26):
                c.create_rectangle(0, i * step, W, (i + 1) * step + 1, outline="")
            for x, y, sz in self.stars:
                c.create_oval(x, y, x + sz, y + sz, fill="#b9a9d6", outline="")
            self.sky_flash = None

        self.layer("sky", 0, sky_build)
        level = round(self.flash * 2) / 2
        if level != self.sky_flash:
            self.sky_flash = level
            rects = [i for i in c.find_withtag("sky") if c.type(i) == "rectangle"]
            for i, item in enumerate(rects):
                c.itemconfigure(item, fill=self.rgb(*self.sky(i * step)))

        # Haunted moon
        def moon(_):
            mx, my = 690, 125
            for r, col in ((105, "#1c0a1e"), (88, "#2e1024")):
                c.create_oval(mx - r, my - r, mx + r, my + r, fill=col, outline="")
            c.create_oval(mx - 60, my - 60, mx + 60, my + 60, fill="#ece0cc", outline="#b8a4c0", width=2)
            for dx, dy, r in ((-18, -12, 12), (16, 10, 9), (-6, 24, 7), (22, -22, 6)):
                c.create_oval(mx + dx - r, my + dy - r, mx + dx + r, my + dy + r, fill="#d6c8b2", outline="")

        self.layer("moon", 0, moon)

        # Huge dragon silhouette in the darkness (drawn before the clouds so they swallow it)
        self.draw_bg_dragon()

        # Drifting storm clouds / fog banks
        for k in range(8):
            x = (k * 230 - sc * 0.04) % (W + 500) - 250
            y = 55 + (k * 61) % 140
            col = self.cloud_colour(x + 130, y + 8)
            c.create_oval(x, y, x + 260, y + 30, fill=col, outline="")
            c.create_oval(x + 50, y - 14, x + 190, y + 16, fill=col, outline="")
            c.create_oval(x + 120, y - 6, x + 240, y + 24, fill=col, outline="")

        # Lightning: in front of the clouds, behind the castles and fog
        self.draw_lightning()

        # Distant castle (small, hazy) and big castle (darker, closer)
        x = (300 - sc * 0.06) % 900
        for i, off in enumerate((0, -900)):
            self.layer(f"far{i}", x + off, lambda v: self.castle(v, 0.55, "#24133e"))
        x = (520 - sc * 0.14) % 1200
        for i, off in enumerate((0, -1200)):
            self.layer(f"near{i}", x + off, lambda v: self.castle(v, 1.15, "#140a24"))

        # Fog rolling over the castle bases
        fog = (62, 38, 92)
        for i in range(9):
            y0 = GROUND - 60 + i * 7
            m = (i + 1) / 9 * 0.92
            b = self.sky(y0)
            col = self.rgb(*[b[j] + (fog[j] - b[j]) * m for j in range(3)])
            c.create_rectangle(0, y0, W, y0 + 8, fill=col, outline="")
        for k in range(7):
            x = (k * 190 - sc * 0.3) % (W + 300) - 150
            y = GROUND - 22 + (k % 3) * 9
            c.create_oval(x, y, x + 120 + k * 8, y + 14, fill=self.rgb(72, 46, 104), outline="")

        # Dead trees
        for i, (px, sz) in enumerate(((120, 80), (560, 95), (930, 70), (1180, 88))):
            self.layer(f"tree{i}", (px - sc * 0.5) % 1400 - 200, lambda v: self.tree(v, GROUND + 2, sz))

        # Graveyard
        for i, (gx, kind) in enumerate(self.graves):
            self.layer(f"grave{i}", (gx - sc * 0.85) % 1500 - 300, lambda v: self.grave(v, kind))

        # Torches
        c.log = self.torch_log = []
        x0 = (200 - sc) % 520
        for k in range(2):
            x = x0 + k * 520
            top = GROUND - 62
            c.create_oval(x - 40, top - 52, x + 40, top + 28, outline="#3d1b10", width=2)
            c.create_oval(x - 26, top - 40, x + 26, top + 14, outline="#6a2c12", width=2)
            c.create_line(x, GROUND + 14, x, top, fill="#2a1e1a", width=5)
            c.create_polygon(x - 11, top - 8, x + 11, top - 8, x + 6, top + 4, x - 6, top + 4,
                             fill="#3a2a22", outline="#6a4a30")
            fl = math.sin(t * 0.5 + k * 2) * 3
            c.create_polygon(x - 9, top - 8, x - 7, top - 22, x - 2 + fl, top - 30 - abs(fl),
                             x + 2, top - 40 + fl, x + 4 + fl * 0.5, top - 26, x + 9, top - 8,
                             fill="#ff7a18", outline="")
            c.create_polygon(x - 4, top - 8, x - 3, top - 18, x + fl * 0.5, top - 28,
                             x + 4, top - 16, x + 5, top - 8, fill="#ffd24a", outline="")

        c.log = None

        # Cobblestone ground (rows speed up toward the viewer)
        c.create_rectangle(0, GROUND, W, H, fill="#0e0916", outline="")
        ys = [GROUND, GROUND + 16, GROUND + 38, GROUND + 70, GROUND + 114, H]
        for r in range(len(ys) - 1):
            wdt = 46 + r * 26
            off = (sc * (0.85 + r * 0.3) + (wdt / 2 if r % 2 else 0)) % wdt

            def row(v):
                c.create_line(0, ys[r], W * 2, ys[r], fill="#2c1f40")
                for k in range(W // wdt + 3):
                    c.create_line(v + k * wdt, ys[r], v + k * wdt, ys[r + 1], fill="#2c1f40")

            self.layer(f"row{r}", -off, row)
        c.create_line(0, GROUND, W, GROUND, fill="#2a0a18", width=7)
        c.create_line(0, GROUND, W, GROUND, fill="#c0204a", width=2)
        self.lightning_reflection()

        # Bats
        for b in self.bats:
            if not self.paused:
                b[0] -= (1.2 + b[2]) * self.speed
                if b[0] < -30:
                    b[0] = W + random.randint(20, 200)
                    b[1] = random.randint(40, 230)
            x, y = b[0], b[1] + math.sin(t * 0.08 + b[3]) * 10
            w = math.sin(t * 0.45 + b[3]) * 8
            c.create_polygon(x, y, x - 8, y - 4 - w, x - 16, y + 2 - w * 0.5, x - 9, y + 1,
                             x - 4, y + 5, x, y + 2, x + 4, y + 5, x + 9, y + 1,
                             x + 16, y + 2 - w * 0.5, x + 8, y - 4 - w, fill="#05020a", outline="")

    def speed_lines(self):
        """Wind-blown ash and embers streaking past."""
        c = self.c
        for a in self.ash:
            if not self.paused:
                a[0] -= a[2] * self.speed * 3
                a[1] += math.sin(self.t * 0.05 + a[0] * 0.02) * 0.4 - a[3]
                if a[0] < -5 or a[1] < 0:
                    a[0], a[1] = W + random.randint(0, 80), random.randint(60, GROUND)
            c.create_line(a[0], a[1], a[0] + 3 + a[2] * self.speed * 4, a[1], fill=a[4], width=1)

    def cape(self, p):
        sx, sy = p["sh"]
        hx, hy = p["hip"]
        s = self.speed
        w = [math.sin(self.t * 0.28 + k) * 7 * s for k in range(4)]
        pts = [sx - 4, sy - 2,
               sx - 35 - w[0], sy - 4 + w[1],
               sx - 85 * s ** 0.4 - w[2], sy + 22 + w[0],
               sx - 120 * s ** 0.4 - w[3], sy + 55 + w[2],
               hx - 70 - w[1], hy + 28 - w[3],
               hx - 6, hy - 2]
        pts[5] += self.vy * 1.5   # cape lags behind vertical motion
        pts[7] += self.vy * 2.6
        pts[9] += self.vy * 2.0
        self.c.create_polygon(*pts, smooth=True, fill=CAPE, outline="#ff2e88", width=2)

    def sword(self, hand, ang=None):
        c = self.c
        hx, hy = hand
        a = ang if ang is not None else -0.62 + 0.18 * math.sin(self.phase * 2)  # blade angle
        dx, dy = math.cos(a), math.sin(a)
        nx, ny = -dy, dx
        tip = (hx + dx * 82, hy + dy * 82)

        # Blade swish trail
        if not self.paused:
            self.trail.append(tip)
            self.trail = self.trail[-(20 if self.jy > 0 else 11):]
        for i in range(1, len(self.trail)):
            f = i / len(self.trail)
            g = int(60 + 180 * f)
            c.create_line(*self.trail[i - 1], *self.trail[i], fill=f"#{0:02x}{g:02x}{255:02x}",
                          width=1 + 5 * f, capstyle="round")

        # Pommel + grip
        c.create_line(hx - dx * 14, hy - dy * 14, hx + dx * 4, hy + dy * 4, fill="#6b3b1a", width=6, capstyle="round")
        c.create_oval(hx - dx * 16 - 4, hy - dy * 16 - 4, hx - dx * 16 + 4, hy - dy * 16 + 4,
                      fill=GOLD, outline=STEEL_DARK)
        # Blade glow + blade
        bx, by = hx + dx * 8, hy + dy * 8
        c.create_line(bx, by, *tip, fill="#0b4a66", width=12, capstyle="round")
        c.create_line(bx, by, *tip, fill="#1aa7c9", width=7, capstyle="round")
        c.create_polygon(bx + nx * 4, by + ny * 4, tip[0] + dx * 6, tip[1] + dy * 6, bx - nx * 4, by - ny * 4,
                         fill="#e8fbff", outline="#7df9ff", width=1)
        c.create_line(bx, by, tip[0], tip[1], fill="#9fe7f5", width=1)  # fuller
        # Crossguard
        gx, gy = hx + dx * 6, hy + dy * 6
        c.create_line(gx + nx * 11, gy + ny * 11, gx - nx * 11, gy - ny * 11,
                      fill=GOLD, width=5, capstyle="round")
        # Tip sparkle
        s = 5 + 4 * abs(math.sin(self.t * 0.3))
        if self.jy > 20 and abs(self.vy) < 3:   # flash at the apex
            s *= 2.2
        for ax, ay in ((s, 0), (0, s), (s * .6, s * .6), (s * .6, -s * .6)):
            c.create_line(tip[0] - ax, tip[1] - ay, tip[0] + ax, tip[1] + ay, fill="#ffffff", width=1)

    # ---------- jump effects ----------
    def draw_ghosts(self):
        cols = ("#16224a", "#1d3568", "#274c88", "#3a73aa")
        n = len(self.ghosts)
        for i, g in enumerate(self.ghosts):
            col = cols[len(cols) - n + i]
            for pts in (g["legs"][0][:3], g["legs"][1][:3], g["arms"][1], [g["hip"], g["sh"], g["head"]]):
                flat = [v for q in pts for v in q]
                self.c.create_line(*flat, fill=col, width=5, capstyle="round", joinstyle="round")

    def draw_rings(self):
        for x, y, r, life in self.rings:
            self.c.create_oval(x - r, y - r * 0.22, x + r, y + r * 0.22,
                               outline=self.rgb(0, 240 * life, 255 * life), width=2)
            if r > 20:
                self.c.create_oval(x - r * 0.6, y - r * 0.13, x + r * 0.6, y + r * 0.13,
                                   outline=self.rgb(120 * life, 60 * life, 255 * life), width=1)

    def draw_air_streaks(self, hx, hy):
        v = abs(self.vy)
        for i in range(7):
            x = hx - 25 + random.uniform(0, 110)
            if self.vy >= 0:   # rising: streaks trail below
                y0 = hy + 40 + random.uniform(0, 110)
                y1 = y0 + 8 + v * 2.2
            else:              # diving: streaks stream above
                y0 = hy - 190 + random.uniform(0, 110)
                y1 = y0 - 8 - v * 2.2
            self.c.create_line(x, y0, x, y1, fill=random.choice(("#7df9ff", "#c9a0ff", "#ffffff")), width=1)

    # ---------- game logic ----------
    def on_action(self, e=None):
        if self.state == "intro":
            self.end_intro(False)
        elif self.state == "ready":
            self.start()
        elif self.state == "dead":
            if self.dead_wait == 0:  # short delay so a panic-click doesn't skip the death screen
                self.start()
        elif not self.paused and self.jy <= 0.01:
            self.vy = 16.5
            self.rings.append([340, GROUND + 2, 8, 1.0])

    def on_down(self, e=None):
        if self.state == "play" and self.jy > 0:
            self.vy = min(self.vy, -14)  # fast fall

    def on_pause(self, e=None):
        if self.state == "play":
            self.paused = not self.paused

    def start(self):
        self.state = "play"
        self.paused = False
        self.score = 0.0
        self.speed = 1.0
        self.jy = self.vy = 0.0
        self.obstacles = []
        self.dust = []
        self.trail = []
        self.since = 0.0
        self.next_gap = 650
        self.next_kind = None
        self.flash = 0
        self.bolt = None
        self.ghosts, self.rings = [], []
        self.shake = self.land_t = 0
        self.chase = 0

    def die(self):
        self.state = "dead"
        self.paused = True
        self.hi = max(self.hi, int(self.score))
        self.dead_wait = 35
        self.strike(340)   # the heavens mark your death

    def landed(self):
        self.land_t, self.shake = 9, 7
        self.rings += [[340, GROUND + 2, 8, 1.0], [340, GROUND + 2, 0, 0.8]]
        for _ in range(12):
            self.dust.append([330 + random.uniform(-10, 60), GROUND - 2, random.uniform(-3, 1.5),
                              -random.uniform(0.5, 2.5), random.uniform(3, 6), 1.0])

    def pick_kind(self):
        s = self.score
        kinds = ["tomb", "crosses", "stakes"]
        if s > 200:
            kinds.append("brazier")
        if s > 350:
            kinds.append("skeleton")
        if s > 450:
            kinds.append("drake")
        if s > 500:
            kinds += ["bat", "bat"]
        if s > 650:
            kinds.append("wyrm")
        if s > 900:
            kinds += ["drake", "wyrm"]
        return random.choice(kinds)

    def spawn(self):
        k = self.next_kind or self.pick_kind()
        self.next_kind = self.pick_kind()
        dims = {"tomb": (32, 50), "crosses": (64, 64), "stakes": (72, 46), "brazier": (30, 64),
                "skeleton": (44, 92), "bat": (52, 30), "drake": (96, 46), "wyrm": (110, 52)}
        w, h = dims[k]
        fy, boost = 0, 0.0
        if k == "tomb":
            h = random.choice((46, 58))
        elif k == "bat":
            fy, boost = random.choice((14, 50)), 0.25
        elif k == "drake":
            fy, boost = 14, 0.3
        elif k == "wyrm":
            fy, boost = 232 + (W + 40 - 450) * 0.45, 0.12
        self.obstacles.append({"kind": k, "x": W + 40, "w": w, "h": h, "fy": fy, "boost": boost})

    def update(self):
        if self.state == "intro":
            self.t += 1
            self.it += 1
            if self.it >= 2340:
                self.end_intro(True)
            return
        if self.state == "dead":
            if self.dead_wait > 0:
                self.dead_wait -= 1
            if self.bolt:
                self.update_lightning()
            return
        if self.paused:
            return
        self.t += 1
        play = self.state == "play"
        if self.chase > 0:
            self.chase -= 1
        self.speed = min(2.3, 1.0 + self.score / 900) if play else 1.0
        self.phase += (0.04 if self.jy > 0 else 0.16) * self.speed
        self.scroll += 6 * self.speed
        if self.land_t > 0:
            self.land_t -= 1
        if self.shake > 0:
            self.shake -= 1
        for r in self.rings:
            r[0] -= 6 * self.speed
            r[2] += 7
            r[3] -= 0.06
        self.rings = [r for r in self.rings if r[3] > 0]
        self.update_lightning()
        # Huge background dragon drifting through the dark
        d = self.bgd
        if d:
            d["x"] += d["vx"]
            if d["x"] < -420 or d["x"] > W + 420:
                self.bgd, self.bgd_cool = None, random.randint(200, 600)
        else:
            self.bgd_cool -= 1
            if self.bgd_cool <= 0:
                vx = random.choice((-1, 1)) * random.uniform(1.0, 1.6)
                self.bgd = {"x": W + 400 if vx < 0 else -400, "vx": vx, "y": random.uniform(55, 150),
                            "s": random.uniform(2.6, 3.4), "f": 1 if vx < 0 else -1,
                            "ph0": random.uniform(0, 6)}
        if not play:
            return

        dx = 6 * self.speed
        self.score += dx / 10

        # Jump physics
        if self.jy > 0 or self.vy > 0:
            self.vy -= 0.95
            self.jy += self.vy
            if self.jy <= 0:
                self.jy, self.vy = 0.0, 0.0
                self.landed()

        # Obstacles
        for o in self.obstacles:
            o["x"] -= dx * (1 + o["boost"])
            if o["kind"] == "wyrm":   # dives in from the sky, then levels off at head height
                o["fy"] = 232 + max(0.0, o["x"] - 450) * 0.45
        self.obstacles = [o for o in self.obstacles if o["x"] > -140]
        self.since += dx
        if self.since >= self.next_gap:
            self.spawn()
            self.since = 0.0
            self.next_gap = (random.uniform(380, 640) + 90 * self.speed
                             + (320 if self.obstacles[-1]["kind"] == "wyrm" else 0)
                             + (260 if self.next_kind == "wyrm" else 0))

        # Collision
        px0, px1 = 318, 376
        py0, py1 = GROUND - self.jy - 200, GROUND - self.jy - 6
        for o in self.obstacles:
            ox0, ox1 = o["x"] + 6, o["x"] + o["w"] - 6
            oy1 = GROUND - o["fy"] - 3
            oy0 = GROUND - o["fy"] - o["h"] + 6
            if px0 < ox1 and px1 > ox0 and py0 < oy1 and py1 > oy0:
                self.die()
                break

    # ---------- obstacles ----------
    def wisp(self, x, y):
        """Floating soul-flame above graves."""
        y += -5 * math.sin(self.t * 0.1 + x * 0.05)
        self.c.create_oval(x - 7, y - 11, x + 7, y + 9, fill="#0f4a4a", outline="")
        self.c.create_polygon(x - 4, y + 6, x - 3, y - 4, x, y - 14, x + 3, y - 4, x + 4, y + 6,
                              fill="#6ff7e0", outline="", smooth=True)

    def draw_obstacles(self):
        for o in self.obstacles:
            getattr(self, "ob_" + o["kind"])(o)

    def ob_tomb(self, o):
        c = self.c
        x, w, h, b = o["x"], o["w"], o["h"], GROUND + 4
        stone, edge = "#241838", "#6a4a92"
        c.create_oval(x, b - h, x + w, b - h + w, fill=stone, outline=edge, width=2)
        c.create_rectangle(x, b - h + w / 2, x + w, b, fill=stone, outline="")
        c.create_line(x, b - h + w / 2, x, b, fill=edge, width=2)
        c.create_line(x + w, b - h + w / 2, x + w, b, fill=edge, width=2)
        cx = x + w / 2
        c.create_line(cx, b - h + 9, cx, b - h + 27, fill=edge, width=3)
        c.create_line(cx - 7, b - h + 16, cx + 7, b - h + 16, fill=edge, width=3)
        c.create_line(x + 7, b - 6, x + 12, b - 17, x + 8, b - 25, fill="#0e0916", width=2)
        self.wisp(cx, b - h - 18)

    def ob_crosses(self, o):
        c = self.c
        x, b = o["x"], GROUND + 4
        for cx, ch, tilt in ((x + 16, 64, 3), (x + 50, 50, -7)):
            top = (cx + tilt, b - ch)
            mid = (cx + tilt * 0.3, b - ch * 0.68)
            for col, wd in (("#2a1810", 9), ("#5a3a22", 5)):
                c.create_line(cx, b, *top, fill=col, width=wd, capstyle="round")
                c.create_line(mid[0] - 13, mid[1] - tilt * 0.4, mid[0] + 13, mid[1] + tilt * 0.4,
                              fill=col, width=wd, capstyle="round")
        self.wisp(x + 50 - 7, b - 50 - 16)

    def ob_stakes(self, o):
        c = self.c
        x, w, h, b = o["x"], o["w"], o["h"], GROUND + 4
        for i in range(5):
            cx = x + 8 + i * (w - 16) / 4
            tx = cx + (i - 2) * 7
            c.create_polygon(cx - 5, b - 8, cx + 5, b - 8, tx, b - h,
                             fill="#4a2e1c", outline="#1a0e08", width=2)
            c.create_polygon(tx - 1.5, b - h + 12, tx + 1.5, b - h + 12, tx, b - h, fill="#c0204a", outline="")
        c.create_rectangle(x, b - 16, x + w, b - 4, fill="#3b2416", outline="#1a0e08", width=2)
        c.create_line(x + 4, b - 12, x + w - 4, b - 12, fill="#6a4a30", width=1)

    def ob_skeleton(self, o):
        c = self.c
        x, b, t = o["x"], GROUND + 4, self.t
        cx = x + o["w"] / 2
        bone = "#d9d2c0"
        sway = math.sin(t * 0.2)
        # Shield (behind)
        c.create_oval(cx - 30, b - 64, cx - 8, b - 40, fill="#3b2416", outline="#6a4a30", width=2)
        c.create_oval(cx - 22, b - 56, cx - 14, b - 48, fill=GOLD, outline="#6a4a30")
        # Legs
        for s in (-1, 1):
            c.create_line(cx + s * 4, b - 36, cx + s * 7, b - 18, cx + s * 9 + sway * 3 * s, b,
                          fill=bone, width=4, capstyle="round", joinstyle="round")
        c.create_line(cx - 9, b - 36, cx + 9, b - 36, fill=bone, width=5, capstyle="round")
        # Spine, ribs, shoulders
        c.create_line(cx, b - 36, cx, b - 68, fill=bone, width=3)
        for i in range(4):
            rw = 10 - i
            c.create_line(cx - rw, b - 62 + i * 7, cx + rw, b - 62 + i * 7, fill=bone, width=3, capstyle="round")
        c.create_line(cx - 12, b - 67, cx + 12, b - 67, fill=bone, width=4, capstyle="round")
        # Sword arm and rusty blade
        c.create_line(cx + 12, b - 67, cx + 20, b - 55 + sway * 2, cx + 15, b - 60 + sway * 2,
                      fill=bone, width=3, capstyle="round", joinstyle="round")
        hx, hy = cx + 15, b - 60 + sway * 2
        c.create_polygon(hx - 2, hy, hx + 3, hy, hx + 6, hy - 38, fill="#8a6a5a", outline="#2a1810")
        c.create_line(hx - 6, hy + 2, hx + 8, hy + 2, fill="#6a4a30", width=3)
        # Skull
        sy = b - 79 + sway
        c.create_oval(cx - 10, sy - 10, cx + 10, sy + 9, fill=bone, outline="#8a8270", width=2)
        c.create_rectangle(cx - 6, sy + 7, cx + 6, sy + 13, fill=bone, outline="#8a8270")
        for dx in (-6, 6):
            c.create_oval(cx + dx - 3.5, sy - 4, cx + dx + 3.5, sy + 3, fill="#05020a", outline="")
            c.create_oval(cx + dx - 1.5, sy - 2, cx + dx + 1.5, sy + 1, fill="#ff2040", outline="")
        c.create_line(cx, sy + 3, cx - 1.5, sy + 6, cx + 1.5, sy + 6, fill="#05020a", width=1)
        for dx in (-3, 0, 3):
            c.create_line(cx + dx, sy + 8, cx + dx, sy + 12, fill="#8a8270", width=1)

    def ob_brazier(self, o):
        c = self.c
        x, b, t = o["x"], GROUND + 4, self.t
        cx = x + o["w"] / 2
        top = b - 36
        c.create_oval(cx - 38, top - 52, cx + 38, top + 20, outline="#3d1b10", width=2)
        for dx, bx in ((-10, -15), (0, 0), (10, 15)):
            c.create_line(cx + dx, top + 4, cx + bx, b, fill="#2b2f3d", width=4)
        c.create_polygon(cx - 15, top, cx + 15, top, cx + 9, top + 12, cx - 9, top + 12,
                         fill="#2b2f3d", outline=GOLD, width=2)
        fl = math.sin(t * 0.5 + x * 0.1) * 3
        c.create_polygon(cx - 11, top, cx - 9, top - 10, cx - 3 + fl, top - 20, cx + 1, top - 28 + fl,
                         cx + 5 + fl * 0.5, top - 16, cx + 11, top, fill="#ff7a18", outline="", smooth=True)
        c.create_polygon(cx - 5, top, cx - 3, top - 8, cx + fl * 0.5, top - 17, cx + 5, top - 7, cx + 6, top,
                         fill="#ffd24a", outline="", smooth=True)
        for i in range(3):
            ey = top - 20 - ((t * 1.3 + i * 17) % 40)
            c.create_oval(cx + math.sin(t * 0.1 + i) * 8 - 1.5, ey, cx + math.sin(t * 0.1 + i) * 8 + 1.5,
                          ey + 3, fill="#ff9a3c", outline="")

    def ob_bat(self, o):
        c = self.c
        t = self.t
        cx = o["x"] + o["w"] / 2
        cy = GROUND - o["fy"] - o["h"] / 2 + math.sin(t * 0.15 + o["x"] * 0.03) * 3
        w = math.sin(t * 0.5 + o["x"] * 0.1) * 12
        pts = (cx, cy, cx - 14, cy - 8 - w, cx - 32, cy + 4 - w * 0.5, cx - 19, cy + 2, cx - 9, cy + 10,
               cx, cy + 4, cx + 9, cy + 10, cx + 19, cy + 2, cx + 32, cy + 4 - w * 0.5, cx + 14, cy - 8 - w)
        c.create_polygon(*pts, fill="#0a0412", outline="#6a3dff", width=2)
        c.create_polygon(cx - 7, cy - 6, cx - 5, cy - 15, cx - 1, cy - 6, fill="#0a0412", outline="#6a3dff")
        c.create_polygon(cx + 1, cy - 6, cx + 5, cy - 15, cx + 7, cy - 6, fill="#0a0412", outline="#6a3dff")
        for dx in (-4, 4):
            c.create_oval(cx + dx - 2.5, cy - 4, cx + dx + 2.5, cy + 1, fill="#ff2040", outline="")
        c.create_line(cx - 2, cy + 4, cx - 2, cy + 8, fill="#ffffff", width=1)
        c.create_line(cx + 2, cy + 4, cx + 2, cy + 8, fill="#ffffff", width=1)

    # ---------- dragons ----------
    def draw_dragon(self, cx, cy, s, ph, tilt, f, pal):
        """Side-view dragon. f=1 faces left, f=-1 faces right. (cx, cy) = body centre, s = scale."""
        c = self.c
        ca, sa = math.cos(tilt), math.sin(tilt)
        ow = max(1, int(round(1.6 * s)))

        def T(lx, ly):
            return (cx + s * (f * lx * ca - ly * sa), cy + s * (f * lx * sa + ly * ca))

        def poly(pts, fill, outline="", w=1, smooth=False):
            c.create_polygon(*[v for q in pts for v in q], fill=fill, outline=outline, width=w, smooth=smooth)

        def line(pts, fill, w, smooth=True):
            c.create_line(*[v for q in pts for v in q], fill=fill, width=max(1, w * s),
                          smooth=smooth and len(pts) > 2, capstyle="round", joinstyle="round")

        def wing(e, fill, edge):
            S = (4, -12)
            wr = (S[0] + 8, S[1] - 30 * e)
            tip = (S[0] + 46, S[1] - 64 * e + 8)
            p1 = (S[0] + 36, S[1] - 34 * e + 10)
            p2 = (S[0] + 24, S[1] - 12 * e + 10)
            p3 = (S[0] + 12, S[1] + 4)
            poly([T(*q) for q in (S, wr, tip, p1, p2, p3)], fill, edge, ow)
            for q in (p1, p2, p3):
                line([T(*wr), T(*q)], edge, 1.4, False)

        wing(0.2 + 0.8 * math.sin(ph - 0.6), pal["wing_far"], pal["edge_far"])      # far wing
        line([T(36, 0), T(62, 7), T(82, 3), T(100, -7)], pal["body"], 8)             # tail
        poly([T(98, -8), T(116, -18), T(108, -3)], pal["dark"], pal["edge"], ow)     # tail spike
        line([T(18, 8), T(26, 20), T(16, 23)], pal["dark"], 4)                       # hind leg
        body = [(-20, -6), (-8, -15), (14, -13), (32, -7), (42, 0), (30, 6), (10, 11), (-8, 12), (-22, 6)]
        poly([T(*q) for q in body], pal["body"], pal["edge"], ow, True)              # torso
        for x in (-4, 6, 16, 26):                                                    # back spikes
            poly([T(x - 3, -13), T(x, -22), T(x + 3, -13)], pal["dark"])
        line([T(-8, 9), T(-14, 20), T(-24, 18)], pal["dark"], 4)                     # front leg
        line([T(-18, -3), T(-34, -10), T(-48, -14)], pal["body"], 12)                # neck
        head = [(-46, -21), (-62, -21), (-82, -12), (-84, -6), (-66, -4), (-48, -6)]
        poly([T(*q) for q in head], pal["body"], pal["edge"], ow)                    # head
        poly([T(-60, -4), T(-82, -5), T(-66, 4), T(-50, 0)], pal["dark"])            # jaw
        line([T(-50, -22), T(-46, -34), T(-37, -40)], pal["dark"], 3.5)              # horns
        line([T(-57, -22), T(-56, -34), T(-48, -41)], pal["dark"], 3)
        for tx in (-76, -70):                                                        # teeth
            poly([T(tx, -5), T(tx + 2, 0), T(tx + 4, -5)], pal["edge"])
        ex, ey = T(-63, -15)
        r = max(1.5, 2.4 * s)
        c.create_oval(ex - 2 * r, ey - 2 * r, ex + 2 * r, ey + 2 * r, fill=pal["eye_glow"], outline="")
        c.create_oval(ex - r, ey - r, ex + r, ey + r, fill=pal["eye"], outline="")
        wing(0.2 + 0.8 * math.sin(ph), pal["wing"], pal["edge"])                     # near wing

    def bg_dragon_pal(self, cy, a):
        """Silhouette palette that melts into the sky colour as alpha a -> 0 (lightning reveals it)."""
        sky = self.sky(cy)

        def mix(rgb, t):
            return self.rgb(*[sky[i] + (rgb[i] - sky[i]) * t for i in range(3)])

        return {"body": mix((5, 3, 10), a), "dark": mix((3, 2, 7), a), "wing": mix((8, 5, 16), a),
                "wing_far": mix((6, 4, 12), a), "edge": mix((40, 24, 66), a * 0.8),
                "edge_far": mix((28, 16, 48), a * 0.7), "eye": mix((255, 60, 70), a),
                "eye_glow": mix((90, 12, 28), a)}

    def draw_bg_dragon(self):
        d = self.bgd
        if not d:
            return
        x = d["x"]
        a = max(0.0, min(1.0, (min(x, W - x) + 40) / 300.0))   # fades in/out toward the screen edges
        if a <= 0:
            return
        t = self.t
        cy = d["y"] + math.sin(t * 0.02 + d["ph0"]) * 12
        tilt = 0.1 * math.sin(t * 0.02 + d["ph0"] + 1)
        self.draw_dragon(x, cy, d["s"], t * 0.05 + d["ph0"], tilt, d["f"], self.bg_dragon_pal(cy, a))

    def embers(self, x, y, col="#ff9a3c"):
        for i in range(3):
            k = (self.t * 2 + i * 13) % 40
            self.c.create_oval(x - k, y - k * 0.15 + math.sin(self.t * 0.3 + i) * 2,
                               x - k + 3, y - k * 0.15 + 3 + math.sin(self.t * 0.3 + i) * 2,
                               fill=col, outline="")

    def ob_drake(self, o):
        """Ember drake skimming the ground: jump over it."""
        t, s = self.t, 0.7
        cx = o["x"] + 82 * s
        cy = GROUND - o["fy"] - o["h"] / 2 + math.sin(t * 0.2 + o["x"] * 0.02) * 3
        self.draw_dragon(cx, cy, s, t * 0.38 + o["x"] * 0.01, 0.06 * math.sin(t * 0.2), 1, DRAKE)
        self.embers(cx - 82 * s, cy - 4 * s)

    def ob_wyrm(self, o):
        """Ice wyrm diving out of the sky, then gliding at head height: DON'T jump."""
        t, s = self.t, 0.85
        k = max(0.0, min(1.0, (o["x"] - 430) / 40))
        cx = o["x"] + 82 * s
        cy = GROUND - o["fy"] - o["h"] / 2
        self.draw_dragon(cx, cy, s, t * 0.3 + o["x"] * 0.01, -0.42 * k, 1, WYRM)
        self.embers(cx - 82 * s, cy - 4 * s, "#7df9ff")

    # ---------- HUD ----------
    def shadow_text(self, x, y, text, font, fill, shade="#07030c", off=3):
        self.c.create_text(x + off, y + off, text=text, font=font, fill=shade)
        self.c.create_text(x, y, text=text, font=font, fill=fill)

    def ft(self, size):
        """Title font (Highcrest)."""
        return (self.title_fam, size) if self.title_ok else (self.title_fam, size, "bold")

    def fb(self, size):
        """Body font (Varnyx)."""
        return (self.body_fam, size)

    def hud(self):
        c = self.c
        c.create_text(W - 16, 18, anchor="e", text=f"Souls  {int(self.score):05d}",
                      fill="#c9a0ff", font=self.fb(13))
        c.create_text(W - 16, 36, anchor="e", text=f"Best  {self.hi:05d}",
                      fill="#8a7aa8", font=self.fb(10))
        c.create_text(W // 2, H - 12, fill="#6f6290", font=self.fb(8),
                      text="click / space / up  jump      down  fast fall      p  pause      l  lightning      r  reflections      esc  quit")
        if self.state == "ready":
            self.shadow_text(W // 2, 100, "Dark Knight", self.ft(32), "#c9a0ff", "#2a1038", 2)
            if (self.t // 30) % 2 == 0:
                self.shadow_text(W // 2, 138, "click to begin your descent", self.fb(11), "#e8dcff", "#2a1038", 1)
            c.create_text(W // 2, 170, text="ember drakes skim the ground: jump      ice wyrms dive from the sky: stay low",
                          fill="#8a7aa8", font=self.fb(9))
        elif self.state == "dead":
            c.create_rectangle(0, H // 2 - 62, W, H // 2 + 42, fill="#07030c", outline="")
            self.shadow_text(W // 2, H // 2 - 20, "You Died", self.ft(42), "#b01030", "#2a0510", 2)
            c.create_text(W // 2, H // 2 + 20, text=f"souls gathered: {int(self.score)}",
                          fill="#8a7aa8", font=self.fb(10))
            if self.dead_wait == 0:
                c.create_text(W // 2, H // 2 + 64, text="click to rise again", fill="#e8dcff", font=self.fb(11))
        elif self.paused:
            self.shadow_text(W // 2, H // 2 - 20, "Paused", self.ft(30), "#c9a0ff", "#2a1038", 2)

    def draw(self):
        c = self.c
        if self.shook != (0, 0):           # undo last frame's shake on cached scenery
            c.move("all", -self.shook[0], -self.shook[1])
            self.shook = (0, 0)
        c.delete("!keep")
        if self.state == "intro":
            self.draw_intro()
            return
        self.background()
        floor = self.marker()          # floor effects get slotted in just under this
        self.speed_lines()
        self.draw_rain(False)
        c.log = obstacle_log = []
        self.draw_obstacles()
        c.log = None
        if self.chase > 0:                 # the dragon falls behind as you escape
            gone = 1 - self.chase / 300
            self.draw_dragon(70 - 420 * gone ** 2, 250 + math.sin(self.t * 0.12) * 15, 1.6,
                             self.t * 0.25, 0.08, -1, DRAKE)

        p = self.pose()
        hx, hy = p["hip"]
        front_leg, back_leg = p["legs"][0], p["legs"][1]
        back_arm, front_arm = p["arms"][0], p["arms"][1]

        sh = 1 / (1 + self.jy / 120)
        c.create_oval(hx + 10 - 65 * sh, GROUND - 6, hx + 10 + 65 * sh, GROUND + 9, fill="#05020f", outline="")

        # Dust kicked up by planted boots
        for lg in (front_leg, back_leg):
            heel, toe = self.foot_pts(lg[2][0], lg[2][1], lg[3])
            if max(heel[1], toe[1]) > GROUND - 3 and random.random() < 0.5:
                self.dust.append([heel[0], GROUND - 2, -random.uniform(1, 3) * self.speed,
                                  -random.uniform(0.5, 2), random.uniform(3, 6), 1.0])
        for d in self.dust:
            d[0] += d[2]; d[1] += d[3]; d[5] -= 0.04; d[4] += 0.1
            if d[5] > 0:
                g = int(120 * d[5]) + 20
                c.create_oval(d[0], d[1], d[0] + d[4], d[1] + d[4],
                              fill=f"#{g:02x}{g // 2:02x}{g + 60 if g < 190 else 255:02x}", outline="")
        self.dust = [d for d in self.dust if d[5] > 0]

        # Jump effects: shockwave rings, afterimages, speed streaks
        self.draw_rings()
        self.draw_ghosts()
        if self.jy > 0.5:
            self.draw_air_streaks(hx, hy)
        if not self.paused:
            if self.jy > 0.5 and self.t % 2 == 0:
                self.ghosts.append(p)
            elif self.jy <= 0.5 and self.ghosts:
                self.ghosts.pop(0)
            self.ghosts = self.ghosts[-4:]

        c.log = knight_log = []
        self.draw_knight(p)
        c.log = None

        # Floor lighting, bottom to top: light pools, mirror reflections, ray-cast shadows
        lights = self.lights()
        c.log = under = []
        self.light_pools(lights)
        c.log = None
        under = [e[0] for e in under]
        if self.reflections:
            under += self.reflect(self.torch_log + obstacle_log + knight_log)
        c.log = shadows = []
        self.ray_shadows(p, lights)
        c.log = None
        for item in under + [e[0] for e in shadows]:
            c.tag_lower(item, floor)

        self.draw_splashes()
        self.draw_rain(True)

        if self.shake > 0:   # landing impact
            s = self.shake * 0.5
            self.shook = (random.uniform(-s, s), random.uniform(-s, s))
            c.move("all", *self.shook)
        self.hud()

    def draw_knight(self, p):
        back_leg, front_leg = p["legs"][1], p["legs"][0]
        back_arm, front_arm = p["arms"][0], p["arms"][1]
        self.cape(p)
        self.draw_arm(back_arm, True)
        self.pauldron(back_arm, True)
        self.draw_leg(back_leg, True)
        self.tasset(back_leg, True)
        self.torso(p)
        self.draw_leg(front_leg, False)
        self.tasset(front_leg, False)
        self.draw_arm(front_arm, False, hand=False)
        self.pauldron(front_arm, False)
        self.sword(front_arm[2], p["sword"])
        self.fist(front_arm[2])
        self.helmet(p)

    # ---------- intro: the knight wakes the dragon ----------
    def replay_intro(self, e=None):
        if self.state in ("ready", "dead"):
            self.start()
            self.state, self.it = "intro", 0

    def end_intro(self, run):
        self.c.delete("all")
        self.pos.clear()
        self.shook = (0, 0)
        self.start()
        if run:
            self.chase = 300
        else:
            self.state = "ready"

    def dungeon(self, _):
        c = self.c
        c.create_rectangle(0, 0, W, H, fill="#100b16", outline="")
        for row in range(10):                       # stone wall
            y = row * 38
            c.create_line(0, y, W, y, fill="#231a2e", width=2)
            for x in range((row % 2) * 45, W, 90):
                c.create_line(x, y, x, y + 38, fill="#231a2e", width=2)
        for x in (60, 400, 740):                    # arched pillars
            c.create_rectangle(x, 90, x + 34, GROUND, fill="#1c1428", outline="#34264a")
            c.create_arc(x + 17, 30, x + 323, 190, start=0, extent=180, style="arc",
                         outline="#34264a", width=12)
        c.create_rectangle(0, GROUND, W, H, fill="#0b0710", outline="#4a2038", width=3)
        for _ in range(130):                        # hoard of gold
            x = random.gauss(150, 110)
            y = GROUND + 8 - random.random() * max(4, 45 - abs(x - 150) * 0.2)
            c.create_oval(x - 6, y - 3, x + 6, y + 3, fill="#b8860b", outline=GOLD)

    # (first frame, last frame, speaker, words)
    LINES = ((60, 160, "buddy", "I'll watch the beast. You find the prisoners."),
             (175, 300, "woman", "Psst! Over here! Please, get us out!"),
             (310, 420, "knight", "Stand back. And stay quiet."),
             (500, 610, "child", "We're free! You did it!"),
             (625, 765, "elder", "Bless you, sir. But don't wake HER..."),
             (775, 850, "knight", "Wake who?"),
             (880, 975, "knight", "Ooh, gold. Surely one coin won't hurt."),
             (1030, 1100, "knight", "...oops."),
             (1130, 1250, "dragon", "Who... disturbs... my nap?"),
             (1290, 1410, "dragon", "THIEF! You let my DINNER escape!"),
             (1430, 1530, "buddy", "Get behind me. I'll hold her!"),
             (1545, 1630, "knight", "Not without you!"),
             (1700, 1780, "buddy", "Stay down! She's mine!"),
             (1970, 2100, "buddy", "Go... live for both of us."),
             (2110, 2190, "knight", "Rowan... NO!"))
    NAMES = {"knight": ("You", "#7df9ff"), "buddy": ("Rowan", "#7dffa0"), "woman": ("Prisoner", "#ffb070"),
             "child": ("Child", "#ffe14a"), "elder": ("Old man", "#d8d8e0"), "dragon": ("Dragon", "#ff5a6a")}
    BUDDY = {STEEL: "#c8a878", STEEL_DIM: "#7a6448", "#8fa0b8": "#a08860", "#aab8cc": "#b09468",
             CAPE: "#146a44", "#ff2e88": "#3ac87a", "#d81b60": "#1f9a5a", "#ff7aa8": "#8affc0",
             "#2a1030": "#10281c", NEON: "#7dffa0"}

    def tip_over(self, tag, angle, px, py):
        """Rotate a drawn character around (px, py) so it can fall."""
        c = self.c
        ca, sa = math.cos(angle), math.sin(angle)

        def rot(x, y):
            return px + (x - px) * ca - (y - py) * sa, py + (x - px) * sa + (y - py) * ca

        for item in c.find_withtag(tag):
            xy = c.coords(item)
            if c.type(item) in ("oval", "arc", "rectangle"):      # move the centre, keep the size
                mx, my = (xy[0] + xy[2]) / 2, (xy[1] + xy[3]) / 2
                nx, ny = rot(mx, my)
                c.move(item, nx - mx, ny - my)
            else:
                c.coords(item, *flatten([rot(x, y) for x, y in zip(xy[::2], xy[1::2])]))

    def actor(self, tag, x, left, phase, sword=None, mood="calm", tint=None, crouch=False):
        """Draw one knight of the cutscene at x. Returns the height of his head."""
        c = self.c
        self.phase, self.trail, self.land_t = phase, [], 9 if crouch else 0
        pose = self.pose()
        if sword is not None:
            pose["sword"] = sword
        c.tag, c.tint = tag, tint
        self.draw_knight(pose)
        self.face(pose["head"], mood)
        c.tag = c.tint = None
        if left:
            c.scale(tag, 330, 0, -1, 1)
        c.move(tag, x - 330, 0)
        self.land_t = 0
        return pose["head"][1]

    def villager(self, x, kind, mood, talking, running):
        """A prisoner with a face: mood is sad, happy, scared or wow."""
        c, t = self.c, self.t
        size, robe, hair = {"woman": (1.0, "#7a3050", "#c8702a"), "child": (0.75, "#2f6a5a", "#4a2a18"),
                            "elder": (0.95, "#4a4a78", "#d8d8e0")}[kind]
        hop = abs(math.sin(t * 0.3 + x)) * (9 if running else 5 if mood == "happy" else 0)
        b = GROUND - hop
        swing = math.sin(t * 0.3 + x) * 12 if running else 4
        for d in (-1, 1):
            c.create_line(x, b - 28 * size, x + d * swing * size, b, fill="#2a1c30", width=6, capstyle="round")
        head_y = b - 76 * size
        c.create_polygon(x - 16 * size, b - 22 * size, x - 9, head_y + 10, x + 9, head_y + 10,
                         x + 16 * size, b - 22 * size, fill=robe, outline="#140c20", width=2)
        hand_y = head_y - 6 if mood == "happy" else head_y + 16 if mood == "scared" else b - 30 * size
        for d in (-1, 1):
            c.create_line(x + d * 7, head_y + 18, x + d * 20 * size, hand_y, fill="#e0b090",
                          width=5, capstyle="round")
        r = 14
        c.create_oval(x - r - 3, head_y - r - 4, x + r + 3, head_y + r - 2, fill=hair, outline="")
        c.create_oval(x - r, head_y - r + 2, x + r, head_y + r + 2, fill="#e8bc98", outline="#8a5a40")
        eye = 3.5 if mood in ("wow", "scared") else 2
        for d in (-1, 1):
            ex = x + d * 5
            c.create_oval(ex - eye, head_y - eye, ex + eye, head_y + eye, fill="#140c20", outline="")
            tilt = {"sad": -3, "scared": -4, "happy": 0, "wow": 0}[mood] * d
            c.create_line(ex - 4, head_y - 7 - tilt / 2, ex + 4, head_y - 7 + tilt / 2, fill="#4a2a18", width=2)
        my = head_y + 9
        if talking and (t // 6) % 2 or mood in ("wow", "scared"):
            c.create_oval(x - 4, my - 3, x + 4, my + 4, fill="#5a1020", outline="")
        else:
            bend = 4 if mood == "happy" else -3
            c.create_line(x - 5, my, x, my + bend, x + 5, my, smooth=True, fill="#5a1020", width=2)
        if kind == "elder":
            c.create_polygon(x - 9, head_y + 12, x + 9, head_y + 12, x, head_y + 32, fill="#d8d8e0")
        if mood == "sad":
            drop = head_y + 4 + (t % 40) * 0.3
            c.create_oval(x - 9, drop, x - 5, drop + 6, fill="#7df9ff", outline="")

    def face(self, head, mood):
        """Expressive eyes in the knight's visor, drawn before he is mirrored."""
        if mood == "calm":
            return
        c = self.c
        x, y = head
        c.create_rectangle(x + 4, y - 11, x + HEAD_R + 3, y + 3, fill="#05020a", outline=GOLD)
        for i, ex in enumerate((x + 9, x + 18)):
            if mood == "happy":
                c.create_line(ex - 4, y - 2, ex, y - 8, ex + 4, y - 2, fill=NEON, width=2)
            elif mood == "shock":
                c.create_oval(ex - 4, y - 9, ex + 4, y + 1, fill="#ffffff", outline=NEON)
                c.create_oval(ex - 1, y - 5, ex + 1, y - 3, fill="#05020a", outline="")
            elif mood == "angry":
                d = 1 if i else -1
                c.create_line(ex - 4, y - 5 + d * 3, ex + 4, y - 5 - d * 3, fill="#ff2040", width=3)
            else:                                    # sheepish
                c.create_oval(ex - 2, y - 3, ex + 2, y + 1, fill=NEON, outline="")

    def draw_intro(self):
        c, n, t = self.c, self.it, self.t
        self.layer("dungeon", 0, self.dungeon)
        for x in (240, 590):                        # flickering torches
            fl = math.sin(t * 0.4 + x) * 4
            c.create_oval(x - 34 - fl, 170, x + 34 + fl, 245, outline="#4a200f", width=3)
            c.create_line(x, 220, x, 252, fill="#4a3428", width=6)
            c.create_polygon(x - 10, 222, x - 5, 204, x + fl, 184, x + 6, 206, x + 10, 222,
                             fill="#ff7a18", smooth=True)
            c.create_oval(x - 4, 206, x + 4, 221, fill="#ffd24a", outline="")
        for i in range(14):                         # drifting dust
            x = (i * 137 + t * (0.3 + i % 3 * 0.2)) % W
            y = 80 + (i * 61) % 260 + math.sin(t * 0.03 + i) * 12
            c.create_oval(x, y, x + 2, y + 2, fill="#6a5a80", outline="")

        line = next((l for l in self.LINES if l[0] <= n < l[1]), None)
        who = line[2] if line else None

        # the dragon: asleep, one eye opens (1100), then rears up (1260)
        rise = max(0.0, min(1.0, (n - 1260) / 60))
        rise = rise * rise * (3 - 2 * rise)
        pal = dict(DRAKE)
        if n < 1100:
            pal["eye"] = pal["eye_glow"] = DRAKE["dark"]
        cy = GROUND - 48 - math.sin(n * 0.04) * 3 - 95 * rise
        tilt = -0.15 * rise
        lunge = 55 * max(0.0, math.sin((n - 1620) * 0.05)) if 1620 < n < 1960 else 0
        self.draw_dragon(150 + lunge, cy, 2.2, n * 0.2 if rise else 0.1, tilt, -1, pal)
        ca, sa = math.cos(tilt), math.sin(tilt)
        ex = 150 + lunge + 2.2 * (63 * ca + 15 * sa)
        ey = cy + 2.2 * (63 * sa - 15 * ca)
        if n < 1100:                                # peaceful closed lid and snores
            c.create_line(ex - 8, ey, ex, ey + 5, ex + 8, ey, smooth=True, fill="#ff5a2a", width=2)
            for i in range(3):
                k = (n + i * 30) % 90
                c.create_text(330 + k * 0.6, ey - 30 - k, text="z", fill="#8a7aa8", font=self.fb(10 + i * 3))
        else:                                       # half-lidded, then furious
            drop = 6 if n >= 1260 else -2
            c.create_line(ex - 18, ey - 16, ex + 14, ey - 12 + drop, fill="#ff5a2a", width=5)
        # the prisoners, then the cage gate that lifts once the lock breaks
        spots = {}
        for i, (kind, home) in enumerate((("woman", 665), ("child", 728), ("elder", 790))):
            go = 780 + (2 - i) * 25                  # they leave one after another
            x = home + max(0, n - go) * 4
            mood = "sad" if n < 300 else "wow" if n < 480 else "happy" if n < 620 else "scared"
            spots[kind] = x
            if x < W + 30:
                self.villager(x, kind, mood, who == kind, n > go)
        lift = max(0, min(150, (n - 460) * 3))
        for x in range(630, 841, 30):
            c.create_line(x, 225, x, GROUND - lift, fill="#6f7b90", width=5)
        for y in (260, 340):
            if y < GROUND - lift:
                c.create_line(630, y, 840, y, fill="#6f7b90", width=5)
        c.create_line(622, 225, 848, 225, fill="#3b4660", width=10)
        if n < 460:                                  # padlock
            c.create_oval(622, 300, 640, 320, outline=GOLD, width=3)
            c.create_rectangle(620, 312, 642, 332, fill=GOLD, outline="#8a6a10")
        elif n < 500:                                # sparks
            for i in range(10):
                a, d = i * 0.63, (n - 460) * 3
                c.create_line(630 + math.cos(a) * d, 320 + math.sin(a) * d,
                              630 + math.cos(a) * (d + 8), 320 + math.sin(a) * (d + 8), fill="#ffd24a", width=3)

        # golden goblet the knight kicks by accident (990)
        k = max(0, n - 990)
        gx = 440 - min(k, 60) * 1.6
        gy = GROUND - 14 - abs(math.sin(k * 0.12)) * max(0, 50 - k * 0.8)
        c.create_polygon(gx - 9, gy - 12, gx + 9, gy - 12, gx + 3, gy, gx + 7, gy + 12,
                         gx - 7, gy + 12, gx - 3, gy, fill=GOLD, outline="#8a6a10")
        if 995 < n < 1060:
            c.create_text(gx + 20, GROUND - 90, text="CLANG!", fill=GOLD, font=self.ft(26))

        def ease(a, b, start, end):
            return a + (b - a) * max(0.0, min(1.0, (n - start) / (end - start)))

        # Rowan: guards, charges, fights, falls
        swing = -0.7 + 1.5 * math.sin(n * 0.22)
        if n < 150:
            bx, walk = ease(820, 390, 0, 150), True
        elif n < 1590:
            bx, walk = 390, False
        else:
            bx, walk = ease(390, 440, 1590, 1630) + (25 * math.sin(n * 0.08) if n < 1870 else 0), n < 1870
        fall = ease(0.0, 1.45, 1900, 1960)
        self.speed = 0.6
        self.actor("buddy", bx, True, n * 0.12 if walk else 0.25,
                   swing if 1630 <= n < 1870 else -0.4, "angry" if 1430 <= n < 1900 else "calm",
                   self.BUDDY, crouch=n >= 1870)
        if fall:
            self.tip_over("buddy", fall, bx + 20, GROUND)

        # you: free the prisoners, kick the goblet, try to help, flee
        left, walk, sword, crouch = False, False, None, False
        if n < 150:
            x, left, walk = ease(930, 540, 0, 150), True, True
        elif n < 860:
            x = 540
        elif n < 1600:
            x, left, walk = ease(540, 500, 930, 990), True, 930 < n < 990
        elif n < 1700:                              # charge in to help
            x, left, walk, sword = ease(500, 545, 1600, 1640), True, True, swing
        elif n < 2230:                              # swatted back by the tail
            x, left, crouch = ease(545, 660, 1700, 1735), True, n < 1850 or 1980 <= n < 2180
        else:
            x, walk = 660 + (n - 2230) * 5, True
        if 430 <= n < 475:                          # slash the lock
            sword = -2.0 + 2.6 * min(1.0, (n - 430) / 28)
        self.speed = 1.6 if n >= 2230 else 0.3
        mood = ("happy" if 480 <= n < 620 or 860 <= n < 990 else
                "sheepish" if 990 <= n < 1100 or 1970 <= n < 2100 else
                "angry" if 310 <= n < 480 or 1545 <= n < 1700 else
                "shock" if n >= 1100 else "calm")
        phase = n * (0.22 if n >= 2230 else 0.08) if walk else 0.25
        head_y = self.actor("actor", x, left, phase, sword, mood, crouch=crouch)

        if 990 <= n < 1130 or 1970 <= n < 2200:     # sweat, then tears
            y = head_y - 6 + (n % 30) * 0.8
            c.create_polygon(x + 30, y - 9, x + 35, y + 2, x + 30, y + 6, x + 25, y + 2,
                             fill="#7df9ff", smooth=True)
        if 775 <= n < 850 or 1100 <= n < 1130:
            c.create_text(x + 38, head_y - 30, text="?" if n < 900 else "!", fill="#ff2040", font=self.ft(30))

        mx, my = 335 + lunge, cy - 8
        if 1690 <= n < 1720:                        # tail swipe
            c.create_arc(300, 250, 600, 440, start=200 - (n - 1690) * 6, extent=80,
                         style="arc", outline="#ff5a2a", width=12)
        if 1640 <= n < 1860 and math.sin(n * 0.22) > 0.85:   # Rowan's blade hits
            for a in range(8):
                c.create_line(mx + 12 * math.cos(a * 0.8), my + 12 * math.sin(a * 0.8),
                              mx + 34 * math.cos(a * 0.8), my + 34 * math.sin(a * 0.8),
                              fill="#ffffff", width=3)
        aim = None
        if 1870 <= n < 1960:
            aim = (bx + 60, GROUND - 70)            # the fatal breath
        elif 2190 <= n < 2290:
            aim = (ease(400, 640, 2190, 2290), GROUND - 80)
        if aim:
            for col, sz in (("#c0204a", 55), ("#ff7a18", 36), ("#ffd24a", 18)):
                r = sz + random.uniform(-6, 6)
                c.create_polygon(mx, my, aim[0], aim[1] - r, aim[0] + r, aim[1], aim[0], aim[1] + r,
                                 fill=col, smooth=True)

        c.create_rectangle(0, 0, W, 40, fill="#000000", outline="")        # cinema bars
        c.create_rectangle(0, H - 56, W, H, fill="#000000", outline="")
        line = next((l for l in self.LINES if l[0] <= n < l[1]), None)
        if line:                                    # subtitles never cover the action
            name, col = self.NAMES[line[2]]
            c.create_text(W // 2, H - 28, text=f"{name}:  {line[3]}", fill=col, font=self.fb(14))
        elif n < 60 or n >= 2230:
            c.create_text(W // 2, H - 28, fill="#e8dcff", font=self.ft(18),
                          text="Deep beneath the keep..." if n < 60 else "Run.")
        c.create_text(W - 16, 20, anchor="e", text="click or space to skip", fill="#8a7aa8", font=self.fb(10))
        if 1270 < n < 1430 or 1690 < n < 1740 or 1870 < n < 1960 or 2190 < n < 2290:
            self.shook = (random.uniform(-4, 4), random.uniform(-4, 4))
            c.move("all", *self.shook)

    def loop(self):
        """Game logic runs at a steady 60 steps per second, even if drawing is slower."""
        now = time.perf_counter()
        self.acc += min(now - self.last, 0.1)
        self.last = now
        steps = 0
        while self.acc >= 1 / FPS:
            self.update()
            self.acc -= 1 / FPS
            steps += 1
        if steps:
            self.draw()
        wait = 1 / FPS - self.acc - (time.perf_counter() - now)
        self.root.after(max(1, int(wait * 1000)), self.loop)


if __name__ == "__main__":
    load_local_fonts()
    try:   # Windows: the default timer is ~15 ms coarse, which alone can cap the frame rate
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception:
        pass
    root = tk.Tk()
    root.title("Dark Knight - Souls Runner")
    root.resizable(False, False)
    Knight(root)
    root.mainloop()
