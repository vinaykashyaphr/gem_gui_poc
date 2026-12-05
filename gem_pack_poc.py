"""
Gem-pattern packing POC (2D core algorithm).

Compares, on synthetic tooth-face outlines, an ablation of three stages:
  A  anchored hex lattice      pattern starts hard against one wall and stops where
                               the last whole stone fits (the rule described in the
                               app's panel text, as I understand it)
  B  A + gap fill              leftover space filled with smaller rounds
  C  B + lattice search        lattice offset (optionally angle) searched for the
                               best result before the same gap fill

All dimensions are mm. The constraint values below are ASSUMPTIONS, not the
client's rules; replace them with the real fitment rules.
Every result is re-checked geometrically (no overlaps, margin respected).
"""
import csv
import math
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon as MplPolygon
from scipy.ndimage import distance_transform_edt
from shapely import contains_xy
from shapely.geometry import Polygon, Point

D_STD = 1.5
SIZES = [1.5, 1.35, 1.2, 1.1, 1.0]
GAP = 0.15
MARGIN = 0.25
RES = 0.015
SAFETY = 1.5 * RES


def rounded(pts, r):
    p = Polygon(pts)
    return p.buffer(-r, join_style=1).buffer(r, join_style=1, resolution=24)


def make_teeth():
    teeth = {}
    teeth["Central"] = rounded([(0.6, 0), (8.0, 0), (8.6, 10.5), (0, 10.5)], 2.2)
    teeth["Lateral"] = rounded([(0.5, 0), (6.3, 0), (6.8, 9.0), (0, 9.0)], 1.9)
    teeth["Canine"] = rounded([(0, 0), (7.6, 0), (7.6, 7.2), (3.8, 10.4), (0, 7.2)], 1.3)
    teeth["Premolar"] = rounded([(0.4, 0), (6.1, 0), (6.5, 8.0), (0, 8.0)], 1.6)
    teeth["Wide central"] = rounded([(0.8, 0), (9.2, 0), (9.8, 11.0), (0, 11.0)], 2.6)
    t = np.linspace(0, 2 * math.pi, 120, endpoint=False)
    rx, ry = 3.6, 4.9
    wob = 1 + 0.06 * np.sin(3 * t + 0.7) + 0.04 * np.sin(5 * t)
    teeth["Irregular"] = Polygon(np.c_[rx * wob * np.cos(t) + rx, ry * wob * np.sin(t) + ry])
    return teeth

def lattice_stones(poly, origin, theta):
    r = D_STD / 2
    s = D_STD + GAP
    minx, miny, maxx, maxy = poly.bounds
    reach = int(max(maxx - minx, maxy - miny) / s) + 4
    a1 = s * np.array([math.cos(theta), math.sin(theta)])
    a2 = s * np.array([math.cos(theta + math.pi / 3), math.sin(theta + math.pi / 3)])
    i, j = np.meshgrid(np.arange(-reach, reach + 1), np.arange(-reach, reach + 1))
    pts = np.asarray(origin)[None, :] + i.reshape(-1, 1) * a1 + j.reshape(-1, 1) * a2
    ok = poly.buffer(-(MARGIN + r))
    if ok.is_empty:
        return np.zeros((0, 2)), a1, a2
    return pts[contains_xy(ok, pts[:, 0], pts[:, 1])], a1, a2


def anchor_origin(poly):
    minx, miny, _, _ = poly.buffer(-MARGIN).bounds
    return np.array([minx + D_STD / 2, miny + D_STD / 2])

class Area:
    """Raster of the usable region; supports fast local blocking and clearance."""

    def __init__(self, poly):
        self.poly = poly
        minx, miny, maxx, maxy = poly.bounds
        self.x0, self.y0 = minx - 0.1, miny - 0.1
        nx = int((maxx - minx + 0.2) / RES) + 1
        ny = int((maxy - miny + 0.2) / RES) + 1
        self.xs = self.x0 + np.arange(nx) * RES
        self.ys = self.y0 + np.arange(ny) * RES
        self.X, self.Y = np.meshgrid(self.xs, self.ys)
        self.base = contains_xy(poly.buffer(-MARGIN), self.X, self.Y)

    def fresh(self, stones):
        free = self.base.copy()
        for s in stones:
            self.block(free, *s)
        return free

    def block(self, free, cx, cy, d):
        rad = d / 2 + GAP
        i0 = max(int((cx - rad - self.x0) / RES) - 1, 0)
        i1 = min(int((cx + rad - self.x0) / RES) + 2, len(self.xs))
        j0 = max(int((cy - rad - self.y0) / RES) - 1, 0)
        j1 = min(int((cy + rad - self.y0) / RES) + 2, len(self.ys))
        sub = free[j0:j1, i0:i1]
        dx = self.X[j0:j1, i0:i1] - cx
        dy = self.Y[j0:j1, i0:i1] - cy
        sub &= (dx * dx + dy * dy) > rad * rad

    @staticmethod
    def clearance(free):
        return distance_transform_edt(free) * RES

    def greedy_fill(self, stones, rng=None):
        out = list(stones)
        free = self.fresh(out)
        while True:
            edt = self.clearance(free)
            mx = edt.max()
            room = mx - SAFETY
            fit = [d for d in SIZES if d / 2 <= room]
            if not fit:
                return out
            if rng is None:
                idx = np.unravel_index(np.argmax(edt), edt.shape)
                d = fit[0]
            else:
                cand = np.argwhere(edt >= mx * 0.93)
                idx = tuple(cand[rng.integers(len(cand))])
                room = edt[idx] - SAFETY
                fit = [d for d in SIZES if d / 2 <= room]
                if not fit:
                    return out
                d = fit[0] if rng.random() < 0.7 else fit[rng.integers(len(fit))]
            cx, cy = self.X[idx], self.Y[idx]
            out.append((cx, cy, d))
            self.block(free, cx, cy, d)

    def largest_hole(self, stones):
        return 2 * float(self.clearance(self.fresh(stones)).max())


def area_of(stones):
    return sum(math.pi * (d / 2) ** 2 for _, _, d in stones)

def method_A(area):
    pts, _, _ = lattice_stones(area.poly, anchor_origin(area.poly), 0.0)
    return [(x, y, D_STD) for x, y in pts]


def method_B(area):
    return area.greedy_fill(method_A(area))


def method_C(area, angles, grid=14, top_k=6):
    poly = area.poly
    base = anchor_origin(poly)
    cands = []
    for th in angles:
        _, a1, a2 = lattice_stones(poly, base, th)
        for u in np.linspace(0, 1, grid, endpoint=False):
            for v in np.linspace(0, 1, grid, endpoint=False):
                pts, _, _ = lattice_stones(poly, base + u * a1 + v * a2, th)
                cands.append((len(pts), pts))
    cands.sort(key=lambda c: -c[0])
    best, seen, tried = None, set(), 0
    for n, pts in cands:
        key = (n, round(float(pts[:, 0].sum()), 2) if len(pts) else 0)
        if key in seen:
            continue
        seen.add(key)
        res = area.greedy_fill([(x, y, D_STD) for x, y in pts])
        score = (area_of(res), len(res))
        if best is None or score > best[0]:
            best = (score, res)
        tried += 1
        if tried >= top_k:
            break
    return best[1]

def validate(poly, stones):
    """Exact geometric check: margin to boundary and stone-to-stone gap."""
    bad = 0
    inner = poly.buffer(-MARGIN)
    for x, y, d in stones:
        if not inner.contains(Point(x, y).buffer(d / 2, resolution=32)):
            bad += 1
    for i in range(len(stones)):
        for j in range(i + 1, len(stones)):
            a, b = stones[i], stones[j]
            if math.hypot(a[0] - b[0], a[1] - b[1]) < a[2] / 2 + b[2] / 2 + GAP - 1e-9:
                bad += 1
    return bad


def metrics(area, stones):
    return dict(
        stones=len(stones),
        std=sum(1 for _, _, d in stones if abs(d - D_STD) < 1e-9),
        small=sum(1 for _, _, d in stones if abs(d - D_STD) >= 1e-9),
        coverage=100 * area_of(stones) / area.poly.area,
        hole=area.largest_hole(stones),
        violations=validate(area.poly, stones),
    )


def draw(ax, poly, stones, title):
    ax.add_patch(MplPolygon(np.array(poly.exterior.coords), closed=True,
                            fc="#d9b44a", ec="#5a4410", lw=1.6))
    for x, y, d in stones:
        std = abs(d - D_STD) < 1e-9
        ax.add_patch(Circle((x, y), d / 2, fc="white" if std else "#bfe3ff",
                            ec="#444444" if std else "#1c5d99", lw=0.8))
    minx, miny, maxx, maxy = poly.bounds
    ax.set_xlim(minx - 0.4, maxx + 0.4)
    ax.set_ylim(miny - 0.4, maxy + 0.4)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title(title, fontsize=9)


def main(angles):
    teeth = make_teeth()
    names = list(teeth)
    labels = ["A  anchored lattice", "B  + gap fill", "C  + lattice search"]
    results = {l: {} for l in labels}
    for name, poly in teeth.items():
        area = Area(poly)
        A = method_A(area)
        B = area.greedy_fill(A)
        C = method_C(area, angles)
        for l, st in zip(labels, (A, B, C)):
            results[l][name] = (st, metrics(area, st))
        print(f"done {name}", file=sys.stderr)

    fig, axes = plt.subplots(3, len(names), figsize=(3.0 * len(names), 9.6))
    for r, l in enumerate(labels):
        for c, name in enumerate(names):
            st, m = results[l][name]
            draw(axes[r, c], teeth[name], st,
                 f"{name}\n{m['stones']} stones, {m['coverage']:.1f}% covered")
        axes[r, 0].set_ylabel(l, fontsize=11, fontweight="bold")
    fig.suptitle("Gem-pattern fill POC on synthetic tooth areas "
                 "(1.5 mm standard, 1.0 mm minimum, 0.15 mm gap, 0.25 mm margin)", fontsize=12)
    fig.text(0.5, 0.004, "white = standard round, blue = smaller round. "
             "Constraint values are assumptions, not the client's rules.", ha="center", fontsize=9)
    fig.tight_layout(rect=(0, 0.02, 1, 0.97))
    fig.savefig("./gem_pack_poc.png", dpi=120)

    print("\nPer tooth: stones / coverage % / largest bare hole mm / violations")
    print(f"{'tooth':14s}" + "".join(f"{l:>24s}" for l in labels))
    for n in names:
        line = f"{n:14s}"
        for l in labels:
            m = results[l][n][1]
            line += f"{m['stones']:>5d}/{m['coverage']:5.1f}%/{m['hole']:4.2f}/{m['violations']:d}   "
        print(line)
    print("\nSummary")
    print(f"{'method':26s}{'stones':>8s}{'mean cov %':>12s}{'cov std':>9s}{'worst hole':>12s}{'violations':>12s}")
    for l in labels:
        covs = [results[l][n][1]["coverage"] for n in names]
        print(f"{l:26s}{sum(results[l][n][1]['stones'] for n in names):>8d}"
              f"{np.mean(covs):>12.1f}{np.std(covs):>9.2f}"
              f"{max(results[l][n][1]['hole'] for n in names):>12.2f}"
              f"{sum(results[l][n][1]['violations'] for n in names):>12d}")

    with open("./gem_pack_metrics.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tooth", "method", "stones", "standard", "small", "coverage_pct",
                    "largest_hole_mm", "constraint_violations"])
        for l in labels:
            for n in names:
                m = results[l][n][1]
                w.writerow([n, l, m["stones"], m["std"], m["small"], round(m["coverage"], 2),
                            round(m["hole"], 3), m["violations"]])


if __name__ == "__main__":
    free = len(sys.argv) > 1 and sys.argv[1] == "free"
    main(tuple(math.radians(a) for a in range(0, 60, 6)) if free else (0.0,))
