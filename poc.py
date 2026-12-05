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

# All dimensions in mm. These values are assumptions.
D_STD = 1.5
SIZES = [1.5, 1.35, 1.2, 1.1, 1.0]
GAP = 0.15
MARGIN = 0.25
RES = 0.015
SAFETY = 1.5 * RES


class Stone:

    def __init__(self, x: float, y: float, d: float):
        self.x = x
        self.y = y
        self.d = d

    def area(self) -> float:
        return math.pi * (self.d / 2) ** 2

    def is_standard(self) -> bool:
        return abs(self.d - D_STD) < 1e-9

    def __repr__(self):
        return f"Stone({self.x:.2f}, {self.y:.2f}, {self.d})"


class Teeth:

    @staticmethod
    def rounded(pts: list, r: float) -> Polygon:
        p = Polygon(pts)
        return p.buffer(-r, join_style=1).buffer(r, join_style=1, resolution=24)

    @staticmethod
    def make() -> dict:
        teeth = {}
        teeth["Central"] = Teeth.rounded([(0.6, 0), (8.0, 0), (8.6, 10.5), (0, 10.5)], 2.2)
        teeth["Lateral"] = Teeth.rounded([(0.5, 0), (6.3, 0), (6.8, 9.0), (0, 9.0)], 1.9)
        teeth["Canine"] = Teeth.rounded([(0, 0), (7.6, 0), (7.6, 7.2), (3.8, 10.4), (0, 7.2)], 1.3)
        teeth["Premolar"] = Teeth.rounded([(0.4, 0), (6.1, 0), (6.5, 8.0), (0, 8.0)], 1.6)
        teeth["Wide central"] = Teeth.rounded([(0.8, 0), (9.2, 0), (9.8, 11.0), (0, 11.0)], 2.6)

        t = np.linspace(0, 2 * math.pi, 120, endpoint=False)
        rx, ry = 3.6, 4.9
        wob = 1 + 0.06 * np.sin(3 * t + 0.7) + 0.04 * np.sin(5 * t)
        teeth["Irregular"] = Polygon(np.c_[rx * wob * np.cos(t) + rx, ry * wob * np.sin(t) + ry])
        return teeth


class Lattice:

    def __init__(self, poly: Polygon):
        self.poly = poly

    def anchor(self) -> np.ndarray:
        minx, miny, _, _ = self.poly.buffer(-MARGIN).bounds
        return np.array([minx + D_STD / 2, miny + D_STD / 2])

    def stones(self, origin: np.ndarray, theta: float):
        r = D_STD / 2
        s = D_STD + GAP
        minx, miny, maxx, maxy = self.poly.bounds
        reach = int(max(maxx - minx, maxy - miny) / s) + 4

        a1 = s * np.array([math.cos(theta), math.sin(theta)])
        a2 = s * np.array([math.cos(theta + math.pi / 3), math.sin(theta + math.pi / 3)])
        i, j = np.meshgrid(np.arange(-reach, reach + 1), np.arange(-reach, reach + 1))
        pts = np.asarray(origin)[None, :] + i.reshape(-1, 1) * a1 + j.reshape(-1, 1) * a2

        ok = self.poly.buffer(-(MARGIN + r))
        if ok.is_empty:
            return [], a1, a2
        pts = pts[contains_xy(ok, pts[:, 0], pts[:, 1])]
        return [Stone(x, y, D_STD) for x, y in pts], a1, a2


class Area:

    def __init__(self, poly: Polygon):
        self.poly = poly
        minx, miny, maxx, maxy = poly.bounds
        self.x0 = minx - 0.1
        self.y0 = miny - 0.1
        nx = int((maxx - minx + 0.2) / RES) + 1
        ny = int((maxy - miny + 0.2) / RES) + 1
        self.xs = self.x0 + np.arange(nx) * RES
        self.ys = self.y0 + np.arange(ny) * RES
        self.X, self.Y = np.meshgrid(self.xs, self.ys)
        self.base = contains_xy(poly.buffer(-MARGIN), self.X, self.Y)

    def fresh(self, stones: list) -> np.ndarray:
        free = self.base.copy()
        for s in stones:
            self.block(free, s)
        return free

    def block(self, free: np.ndarray, s: Stone):
        rad = s.d / 2 + GAP
        i0 = max(int((s.x - rad - self.x0) / RES) - 1, 0)
        i1 = min(int((s.x + rad - self.x0) / RES) + 2, len(self.xs))
        j0 = max(int((s.y - rad - self.y0) / RES) - 1, 0)
        j1 = min(int((s.y + rad - self.y0) / RES) + 2, len(self.ys))
        sub = free[j0:j1, i0:i1]
        dx = self.X[j0:j1, i0:i1] - s.x
        dy = self.Y[j0:j1, i0:i1] - s.y
        sub &= (dx * dx + dy * dy) > rad * rad

    @staticmethod
    def clearance(free: np.ndarray) -> np.ndarray:
        return distance_transform_edt(free) * RES

    def greedy_fill(self, stones: list) -> list:
        out = list(stones)
        free = self.fresh(out)
        while True:
            edt = self.clearance(free)
            room = edt.max() - SAFETY
            fit = [d for d in SIZES if d / 2 <= room]
            if not fit:
                return out

            idx = np.unravel_index(np.argmax(edt), edt.shape)
            s = Stone(self.X[idx], self.Y[idx], fit[0])
            out.append(s)
            self.block(free, s)

    def largest_hole(self, stones: list) -> float:
        return 2 * float(self.clearance(self.fresh(stones)).max())


class Packer:

    def __init__(self, area: Area):
        self.area = area
        self.lattice = Lattice(area.poly)

    @staticmethod
    def total_area(stones: list) -> float:
        return sum(s.area() for s in stones)

    def method_a(self) -> list:
        stones, _, _ = self.lattice.stones(self.lattice.anchor(), 0.0)
        return stones

    def method_b(self) -> list:
        return self.area.greedy_fill(self.method_a())

    def method_c(self, angles: tuple, grid: int = 14, top_k: int = 6) -> list:
        base = self.lattice.anchor()
        cands = []
        for th in angles:
            _, a1, a2 = self.lattice.stones(base, th)
            for u in np.linspace(0, 1, grid, endpoint=False):
                for v in np.linspace(0, 1, grid, endpoint=False):
                    stones, _, _ = self.lattice.stones(base + u * a1 + v * a2, th)
                    cands.append(stones)
        cands.sort(key=lambda c: -len(c))

        best = None
        seen = set()
        tried = 0
        for stones in cands:
            key = (len(stones), round(sum(s.x for s in stones), 2))
            if key in seen:
                continue
            seen.add(key)

            res = self.area.greedy_fill(stones)
            score = (self.total_area(res), len(res))
            if best is None or score > best[0]:
                best = (score, res)

            tried += 1
            if tried >= top_k:
                break
        return best[1]


class Checker:

    @staticmethod
    def violations(poly: Polygon, stones: list) -> int:
        bad = 0
        inner = poly.buffer(-MARGIN)
        for s in stones:
            if not inner.contains(Point(s.x, s.y).buffer(s.d / 2, resolution=32)):
                bad += 1

        for i in range(len(stones)):
            for j in range(i + 1, len(stones)):
                a, b = stones[i], stones[j]
                if math.hypot(a.x - b.x, a.y - b.y) < a.d / 2 + b.d / 2 + GAP - 1e-9:
                    bad += 1
        return bad

    @staticmethod
    def metrics(area: Area, stones: list) -> dict:
        std = sum(1 for s in stones if s.is_standard())
        return dict(
            stones=len(stones),
            std=std,
            small=len(stones) - std,
            coverage=100 * Packer.total_area(stones) / area.poly.area,
            hole=area.largest_hole(stones),
            violations=Checker.violations(area.poly, stones),
        )


class Report:

    def __init__(self, teeth: dict, labels: list, results: dict):
        self.teeth = teeth
        self.labels = labels
        self.results = results

    @staticmethod
    def draw(ax, poly: Polygon, stones: list, title: str):
        ax.add_patch(MplPolygon(np.array(poly.exterior.coords), closed=True,
                                fc="#d9b44a", ec="#5a4410", lw=1.6))
        for s in stones:
            std = s.is_standard()
            ax.add_patch(Circle((s.x, s.y), s.d / 2,
                                fc="white" if std else "#bfe3ff",
                                ec="#444444" if std else "#1c5d99", lw=0.8))
        minx, miny, maxx, maxy = poly.bounds
        ax.set_xlim(minx - 0.4, maxx + 0.4)
        ax.set_ylim(miny - 0.4, maxy + 0.4)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(title, fontsize=9)

    def save_image(self, path: str):
        names = list(self.teeth)
        fig, axes = plt.subplots(3, len(names), figsize=(3.0 * len(names), 9.6))
        for r, l in enumerate(self.labels):
            for c, name in enumerate(names):
                st, m = self.results[l][name]
                self.draw(axes[r, c], self.teeth[name], st,
                          f"{name}\n{m['stones']} stones, {m['coverage']:.1f}% covered")
            axes[r, 0].set_ylabel(l, fontsize=11, fontweight="bold")

        fig.suptitle("Gem-pattern fill POC on synthetic tooth areas "
                     "(1.5 mm standard, 1.0 mm minimum, 0.15 mm gap, 0.25 mm margin)",
                     fontsize=12)
        fig.text(0.5, 0.004, "white = standard round, blue = smaller round. "
                 "Constraint values are assumptions, not the client's rules.",
                 ha="center", fontsize=9)
        fig.tight_layout(rect=(0, 0.02, 1, 0.97))
        fig.savefig(path, dpi=120)

    def print_tables(self):
        names = list(self.teeth)
        print("\nPer tooth: stones / coverage % / largest bare hole mm / violations")
        print(f"{'tooth':14s}" + "".join(f"{l:>24s}" for l in self.labels))
        for n in names:
            line = f"{n:14s}"
            for l in self.labels:
                m = self.results[l][n][1]
                line += f"{m['stones']:>5d}/{m['coverage']:5.1f}%/{m['hole']:4.2f}/{m['violations']:d}   "
            print(line)

        print("\nSummary")
        print(f"{'method':26s}{'stones':>8s}{'mean cov %':>12s}{'cov std':>9s}"
              f"{'worst hole':>12s}{'violations':>12s}")
        for l in self.labels:
            ms = [self.results[l][n][1] for n in names]
            covs = [m["coverage"] for m in ms]
            print(f"{l:26s}{sum(m['stones'] for m in ms):>8d}"
                  f"{np.mean(covs):>12.1f}{np.std(covs):>9.2f}"
                  f"{max(m['hole'] for m in ms):>12.2f}"
                  f"{sum(m['violations'] for m in ms):>12d}")

    def save_csv(self, path: str):
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["tooth", "method", "stones", "standard", "small", "coverage_pct",
                        "largest_hole_mm", "constraint_violations"])
            for l in self.labels:
                for n in self.teeth:
                    m = self.results[l][n][1]
                    w.writerow([n, l, m["stones"], m["std"], m["small"],
                                round(m["coverage"], 2), round(m["hole"], 3), m["violations"]])


def run(angles: tuple):
    teeth = Teeth.make()
    labels = ["A  anchored lattice", "B  + gap fill", "C  + lattice search"]
    results = {l: {} for l in labels}

    for name, poly in teeth.items():
        area = Area(poly)
        packer = Packer(area)
        a = packer.method_a()
        b = area.greedy_fill(a)
        c = packer.method_c(angles)
        for l, st in zip(labels, (a, b, c)):
            results[l][name] = (st, Checker.metrics(area, st))
        print(f"done {name}", file=sys.stderr)

    report = Report(teeth, labels, results)
    report.save_image("./gem_pack_poc.png")
    report.print_tables()
    report.save_csv("./gem_pack_metrics.csv")


if __name__ == "__main__":

    free = len(sys.argv) > 1 and sys.argv[1] == "free"
    angles = tuple(math.radians(a) for a in range(0, 60, 6)) if free else (0.0,)
    run(angles)