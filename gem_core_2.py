import csv
import json
import math

import numpy as np
from matplotlib.figure import Figure
from matplotlib.patches import Circle, Polygon as MplPolygon
from scipy.ndimage import distance_transform_edt
from shapely import contains_xy
from shapely.geometry import Polygon, Point


class Cancelled(Exception):
    pass


class Params:

    def __init__(self, d_std: float = 1.5, sizes: list | None = None,
                 gap: float = 0.15, margin: float = 0.25, res: float = 0.015):
        self.d_std = d_std
        self.sizes = sizes if sizes is not None else [1.5, 1.35, 1.2, 1.1, 1.0]
        self.gap = gap
        self.margin = margin
        self.res = res

    @property
    def safety(self) -> float:
        return 1.5 * self.res

    def fit_sizes(self) -> list:
        smaller = {d for d in self.sizes if 0 < d < self.d_std}
        return [self.d_std] + sorted(smaller, reverse=True)

    def check(self):
        if self.d_std <= 0:
            raise ValueError("Standard stone diameter must be above 0.")
        if self.gap < 0 or self.margin < 0:
            raise ValueError("Gap and margin cannot be negative.")
        if self.res <= 0 or self.res > self.d_std / 10:
            raise ValueError("Resolution must be above 0 and at most a tenth of the standard diameter.")

    def to_dict(self) -> dict:
        return dict(self.__dict__)


class Search:

    def __init__(self, angles: bool = False, step: float = 6.0, grid: int = 14, top_k: int = 6):
        self.angles = angles
        self.step = step
        self.grid = grid
        self.top_k = top_k

    def angle_list(self) -> tuple:
        if not self.angles:
            return (0.0,)
        return tuple(math.radians(a) for a in np.arange(0, 60, self.step))

    def check(self):
        if self.step <= 0 or self.grid < 1 or self.top_k < 1:
            raise ValueError("Search step, grid and top-k must be positive.")

    def to_dict(self) -> dict:
        return dict(self.__dict__)


class Tooth:

    def __init__(self, name: str, points: list, radius: float = 0.0):
        self.name = name
        self.points = points
        self.radius = radius

    def polygon(self) -> Polygon:
        if len(self.points) < 3:
            raise ValueError(f"'{self.name}' needs at least 3 vertices.")
        poly = Polygon(self.points)
        if poly.area <= 0 or not poly.is_valid:
            raise ValueError(f"'{self.name}' outline crosses itself or has no area.")
        if self.radius > 0:
            poly = poly.buffer(-self.radius, join_style=1).buffer(self.radius, join_style=1, resolution=24)
        if poly.is_empty or poly.geom_type != "Polygon":
            raise ValueError(f"'{self.name}': corner radius is too large for this outline.")
        return poly

    def to_dict(self) -> dict:
        return dict(name=self.name, radius=self.radius, points=[list(p) for p in self.points])

    @staticmethod
    def from_dict(d: dict) -> "Tooth":
        return Tooth(d["name"], [(float(x), float(y)) for x, y in d["points"]], float(d["radius"]))


class Teeth:

    @staticmethod
    def defaults() -> list:
        t = np.linspace(0, 2 * math.pi, 40, endpoint=False)
        rx, ry = 3.6, 4.9
        wob = 1 + 0.06 * np.sin(3 * t + 0.7) + 0.04 * np.sin(5 * t)
        irregular = [(round(float(x), 3), round(float(y), 3))
                     for x, y in zip(rx * wob * np.cos(t) + rx, ry * wob * np.sin(t) + ry)]
        return [
            Tooth("Central", [(0.6, 0), (8.0, 0), (8.6, 10.5), (0, 10.5)], 2.2),
            Tooth("Lateral", [(0.5, 0), (6.3, 0), (6.8, 9.0), (0, 9.0)], 1.9),
            Tooth("Canine", [(0, 0), (7.6, 0), (7.6, 7.2), (3.8, 10.4), (0, 7.2)], 1.3),
            Tooth("Premolar", [(0.4, 0), (6.1, 0), (6.5, 8.0), (0, 8.0)], 1.6),
            Tooth("Wide central", [(0.8, 0), (9.2, 0), (9.8, 11.0), (0, 11.0)], 2.6),
            Tooth("Irregular", irregular, 0.0),
        ]


class Project:

    def __init__(self, params: Params, search: Search, teeth: list):
        self.params = params
        self.search = search
        self.teeth = teeth

    @staticmethod
    def defaults() -> "Project":
        return Project(Params(), Search(), Teeth.defaults())

    def polygons(self) -> dict:
        if not self.teeth:
            raise ValueError("Add at least one tooth.")
        polys = {}
        for t in self.teeth:
            name = t.name.strip()
            if not name:
                raise ValueError("Every tooth needs a name.")
            if name in polys:
                raise ValueError(f"Tooth name '{name}' is used twice.")
            polys[name] = t.polygon()
        return polys

    def check(self):
        self.params.check()
        self.search.check()
        self.polygons()

    def to_dict(self) -> dict:
        return dict(params=self.params.to_dict(), search=self.search.to_dict(),
                    teeth=[t.to_dict() for t in self.teeth])

    @staticmethod
    def from_dict(data: dict) -> "Project":
        return Project(Params(**data["params"]), Search(**data["search"]),
                       [Tooth.from_dict(t) for t in data["teeth"]])

    def save(self, path: str):
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    @staticmethod
    def load(path: str) -> "Project":
        with open(path) as f:
            return Project.from_dict(json.load(f))


class Stone:

    def __init__(self, x: float, y: float, d: float, standard: bool = False):
        self.x = x
        self.y = y
        self.d = d
        self.standard = standard

    def area(self) -> float:
        return math.pi * (self.d / 2) ** 2

    def __repr__(self):
        return f"Stone({self.x:.2f}, {self.y:.2f}, {self.d})"


class Lattice:

    def __init__(self, poly: Polygon, params: Params):
        self.poly = poly
        self.params = params

    def anchor(self) -> np.ndarray:
        minx, miny, _, _ = self.poly.buffer(-self.params.margin).bounds
        return np.array([minx + self.params.d_std / 2, miny + self.params.d_std / 2])

    def stones(self, origin: np.ndarray, theta: float):
        p = self.params
        r = p.d_std / 2
        s = p.d_std + p.gap
        minx, miny, maxx, maxy = self.poly.bounds
        reach = int(max(maxx - minx, maxy - miny) / s) + 4

        a1 = s * np.array([math.cos(theta), math.sin(theta)])
        a2 = s * np.array([math.cos(theta + math.pi / 3), math.sin(theta + math.pi / 3)])
        i, j = np.meshgrid(np.arange(-reach, reach + 1), np.arange(-reach, reach + 1))
        pts = np.asarray(origin)[None, :] + i.reshape(-1, 1) * a1 + j.reshape(-1, 1) * a2

        ok = self.poly.buffer(-(p.margin + r))
        if ok.is_empty:
            return [], a1, a2
        pts = pts[contains_xy(ok, pts[:, 0], pts[:, 1])]
        return [Stone(x, y, p.d_std, True) for x, y in pts], a1, a2


class Area:

    def __init__(self, poly: Polygon, params: Params):
        self.poly = poly
        self.params = params
        self.cancelled = lambda: False

        res = params.res
        minx, miny, maxx, maxy = poly.bounds
        self.x0 = minx - 0.1
        self.y0 = miny - 0.1
        nx = int((maxx - minx + 0.2) / res) + 1
        ny = int((maxy - miny + 0.2) / res) + 1
        self.xs = self.x0 + np.arange(nx) * res
        self.ys = self.y0 + np.arange(ny) * res
        self.X, self.Y = np.meshgrid(self.xs, self.ys)
        self.base = contains_xy(poly.buffer(-params.margin), self.X, self.Y)

    def fresh(self, stones: list) -> np.ndarray:
        free = self.base.copy()
        for s in stones:
            self.block(free, s)
        return free

    def block(self, free: np.ndarray, s: Stone):
        res = self.params.res
        rad = s.d / 2 + self.params.gap
        i0 = max(int((s.x - rad - self.x0) / res) - 1, 0)
        i1 = min(int((s.x + rad - self.x0) / res) + 2, len(self.xs))
        j0 = max(int((s.y - rad - self.y0) / res) - 1, 0)
        j1 = min(int((s.y + rad - self.y0) / res) + 2, len(self.ys))
        sub = free[j0:j1, i0:i1]
        dx = self.X[j0:j1, i0:i1] - s.x
        dy = self.Y[j0:j1, i0:i1] - s.y
        sub &= (dx * dx + dy * dy) > rad * rad

    def clearance(self, free: np.ndarray) -> np.ndarray:
        return distance_transform_edt(free) * self.params.res

    def greedy_fill(self, stones: list) -> list:
        p = self.params
        sizes = p.fit_sizes()
        out = list(stones)
        free = self.fresh(out)
        while True:
            if self.cancelled():
                raise Cancelled()
            edt = self.clearance(free)
            room = edt.max() - p.safety
            fit = [d for d in sizes if d / 2 <= room]
            if not fit:
                return out

            idx = np.unravel_index(np.argmax(edt), edt.shape)
            s = Stone(self.X[idx], self.Y[idx], fit[0], abs(fit[0] - p.d_std) < 1e-9)
            out.append(s)
            self.block(free, s)

    def largest_hole(self, stones: list) -> float:
        return 2 * float(self.clearance(self.fresh(stones)).max())


class Packer:

    def __init__(self, area: Area):
        self.area = area
        self.lattice = Lattice(area.poly, area.params)

    @staticmethod
    def total_area(stones: list) -> float:
        return sum(s.area() for s in stones)

    def method_a(self) -> list:
        stones, _, _ = self.lattice.stones(self.lattice.anchor(), 0.0)
        return stones

    def method_b(self) -> list:
        return self.area.greedy_fill(self.method_a())

    def method_c(self, search: Search) -> list:
        base = self.lattice.anchor()
        cands = []
        for th in search.angle_list():
            _, a1, a2 = self.lattice.stones(base, th)
            for u in np.linspace(0, 1, search.grid, endpoint=False):
                for v in np.linspace(0, 1, search.grid, endpoint=False):
                    stones, _, _ = self.lattice.stones(base + u * a1 + v * a2, th)
                    cands.append(stones)
            if self.area.cancelled():
                raise Cancelled()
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
            if tried >= search.top_k:
                break
        return best[1]


class Checker:

    @staticmethod
    def violations(poly: Polygon, stones: list, params: Params) -> int:
        bad = 0
        inner = poly.buffer(-params.margin)
        for s in stones:
            if not inner.contains(Point(s.x, s.y).buffer(s.d / 2, resolution=32)):
                bad += 1

        for i in range(len(stones)):
            for j in range(i + 1, len(stones)):
                a, b = stones[i], stones[j]
                if math.hypot(a.x - b.x, a.y - b.y) < a.d / 2 + b.d / 2 + params.gap - 1e-9:
                    bad += 1
        return bad

    @staticmethod
    def metrics(area: Area, stones: list) -> dict:
        std = sum(1 for s in stones if s.standard)
        return dict(
            stones=len(stones),
            std=std,
            small=len(stones) - std,
            coverage=100 * Packer.total_area(stones) / area.poly.area,
            hole=area.largest_hole(stones),
            violations=Checker.violations(area.poly, stones, area.params),
        )


class Engine:

    LABELS = ["A  anchored lattice", "B  + gap fill", "C  + lattice search"]

    @staticmethod
    def run(project: Project, progress, cancelled) -> dict:
        polys = project.polygons()
        results = {l: {} for l in Engine.LABELS}
        total = 3 * len(polys)
        step = 0

        for name, poly in polys.items():
            area = Area(poly, project.params)
            area.cancelled = cancelled
            packer = Packer(area)
            makers = (packer.method_a, packer.method_b, lambda: packer.method_c(project.search))
            for label, make in zip(Engine.LABELS, makers):
                if cancelled():
                    raise Cancelled()
                progress(step, total, f"{name}: {label}")
                stones = make()
                results[label][name] = (stones, Checker.metrics(area, stones))
                step += 1

        progress(total, total, "Done")
        return results


class Report:

    @staticmethod
    def draw(ax, poly: Polygon, stones: list, title: str):
        ax.add_patch(MplPolygon(np.array(poly.exterior.coords), closed=True,
                                fc="#d9b44a", ec="#5a4410", lw=1.6))
        for s in stones:
            ax.add_patch(Circle((s.x, s.y), s.d / 2,
                                fc="white" if s.standard else "#bfe3ff",
                                ec="#444444" if s.standard else "#1c5d99", lw=0.8))
        minx, miny, maxx, maxy = poly.bounds
        ax.set_xlim(minx - 0.4, maxx + 0.4)
        ax.set_ylim(miny - 0.4, maxy + 0.4)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(title, fontsize=9)

    @staticmethod
    def draw_outline(ax, tooth: Tooth, margin: float):
        pts = np.array(tooth.points, dtype=float).reshape(-1, 2)
        try:
            poly = tooth.polygon()
            ax.add_patch(MplPolygon(np.array(poly.exterior.coords), closed=True,
                                    fc="#d9b44a", ec="#5a4410", lw=1.6))
            inner = poly.buffer(-margin) if margin > 0 else poly
            for g in getattr(inner, "geoms", [inner]):
                if not g.is_empty:
                    x, y = g.exterior.xy
                    ax.plot(x, y, "--", color="#a33", lw=1)
            ax.set_title(f"{tooth.name}: area {poly.area:.1f} mm² (dashed = margin limit)", fontsize=10)
        except ValueError as e:
            ax.set_title(str(e), fontsize=10, color="#a33")
        if len(pts):
            ax.plot(pts[:, 0], pts[:, 1], "o", ms=3, color="#5a4410")
            for i, (x, y) in enumerate(pts, 1):
                ax.annotate(str(i), (x, y), textcoords="offset points", xytext=(4, 4), fontsize=8)
            ax.set_xlim(pts[:, 0].min() - 1, pts[:, 0].max() + 1)
            ax.set_ylim(pts[:, 1].min() - 1, pts[:, 1].max() + 1)
        ax.set_aspect("equal")
        ax.grid(alpha=0.3)
        ax.set_xlabel("X (mm)")
        ax.set_ylabel("Y (mm)")

    @staticmethod
    def figure(fig: Figure, polys: dict, results: dict, params: Params, only: str | None = None):
        fig.clear()
        labels = Engine.LABELS
        if only:
            cells = [[(l, only) for l in labels]]
        else:
            cells = [[(l, n) for n in polys] for l in labels]
        axes = fig.subplots(len(cells), len(cells[0]), squeeze=False)

        for r, line in enumerate(cells):
            for c, (l, n) in enumerate(line):
                stones, m = results[l][n]
                ax = axes[r][c]
                Report.draw(ax, polys[n], stones, "")
                ax.set_xlabel(f"{m['stones']} stones, {m['coverage']:.1f}%", fontsize=8)
                if only:
                    ax.set_title(l, fontsize=10)
                else:
                    ax.set_title(n if r == 0 else "", fontsize=9)
                    if c == 0:
                        ax.set_ylabel(l[0], fontsize=12, fontweight="bold", rotation=0, labelpad=10)

        small = min(params.fit_sizes())
        fig.suptitle(f"Gem-pattern fill: {params.d_std:g} mm standard, {small:g} mm minimum, "
                     f"{params.gap:g} mm gap, {params.margin:g} mm margin", fontsize=10)
        fig.text(0.5, 0.005, "  |  ".join(labels) + "  |  white = standard, blue = smaller",
                 ha="center", fontsize=8)
        fig.tight_layout(rect=(0, 0.03, 1, 0.95))

    @staticmethod
    def rows(results: dict, names: list) -> list:
        rows = []
        for l in Engine.LABELS:
            for n in names:
                m = results[l][n][1]
                rows.append(dict(tooth=n, method=l, stones=m["stones"], standard=m["std"],
                                 small=m["small"], coverage_pct=round(m["coverage"], 2),
                                 largest_hole_mm=round(m["hole"], 3),
                                 constraint_violations=m["violations"]))
        return rows

    @staticmethod
    def summary(results: dict, names: list) -> list:
        out = []
        for l in Engine.LABELS:
            ms = [results[l][n][1] for n in names]
            covs = [m["coverage"] for m in ms]
            out.append(dict(method=l, stones=sum(m["stones"] for m in ms),
                            mean_cov=float(np.mean(covs)), cov_std=float(np.std(covs)),
                            worst_hole=max(m["hole"] for m in ms),
                            violations=sum(m["violations"] for m in ms)))
        return out

    @staticmethod
    def save_csv(path: str, rows: list):
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
