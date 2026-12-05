import copy
import io
import json
import re

import pandas as pd
import streamlit as st
from matplotlib.figure import Figure

from gem_core_2 import Engine, Params, Project, Report, Search, Teeth, Tooth

COLS = ["X (mm)", "Y (mm)"]


class Slot:

    def __init__(self, tooth: Tooth):
        self.tooth = tooth
        self.frame = pd.DataFrame(tooth.points, columns=COLS)
        self.ver = 0

    @property
    def key(self) -> str:
        return f"verts_{id(self)}_{self.ver}"

    def reset(self, points: list):
        self.frame = pd.DataFrame(points, columns=COLS)
        self.ver += 1


class App:

    def __init__(self):
        st.set_page_config(page_title="Gem pattern packing", layout="wide")
        if "slots" not in st.session_state:
            self.write(Project.defaults())
        self.slots: list = st.session_state.slots

    def write(self, project: Project):
        p, s = project.params, project.search
        st.session_state.update(
            d_std=p.d_std, sizes=", ".join(f"{d:g}" for d in p.sizes), gap=p.gap,
            margin=p.margin, res=p.res, angles=s.angles, step=s.step, grid=s.grid, top_k=s.top_k)
        st.session_state.slots = [Slot(t) for t in project.teeth]
        st.session_state.sel = 0
        st.session_state.results = None

    def read(self) -> Project:
        ss = st.session_state
        try:
            sizes = [float(x) for x in re.split(r"[,;\s]+", ss.sizes.strip()) if x]
        except ValueError:
            raise ValueError("Stone sizes must be numbers separated by commas.")
        return Project(Params(ss.d_std, sizes, ss.gap, ss.margin, ss.res),
                       Search(ss.angles, ss.step, ss.grid, ss.top_k),
                       [s.tooth for s in self.slots])

    def pull(self):
        for s in self.slots:
            s.tooth.name = st.session_state.get(f"name_{id(s)}", s.tooth.name)
            s.tooth.radius = st.session_state.get(f"rad_{id(s)}", s.tooth.radius)

    def sidebar(self) -> bool:
        with st.sidebar:
            st.header("Fitment rules (mm)")
            st.number_input("Standard stone diameter", 0.1, 20.0, step=0.05, format="%.3f", key="d_std",
                            help="Diameter of the main round stone. The hex lattice is built from it.")
            st.text_input("Smaller stone sizes", key="sizes",
                          help="Comma separated. Used to fill leftover space, largest that fits first.")
            st.number_input("Gap between stones", 0.0, 5.0, step=0.01, format="%.3f", key="gap",
                            help="Minimum clear distance between two stones.")
            st.number_input("Margin to outline", 0.0, 5.0, step=0.01, format="%.3f", key="margin",
                            help="Minimum clear distance between a stone and the tooth edge.")
            st.number_input("Search resolution", 0.01, 0.2, step=0.005, format="%.3f", key="res",
                            help="Smaller is more exact but slower.")

            st.header("Lattice search (C)")
            st.checkbox("Also search lattice angle", key="angles",
                        help="Slower. On the free web host keep the grid small when this is on.")
            st.number_input("Angle step (deg)", 1.0, 30.0, step=1.0, key="step")
            st.number_input("Offset grid", 2, 40, step=1, key="grid")
            st.number_input("Candidates to fill", 1, 30, step=1, key="top_k")

            run = st.button("Run packing", type="primary", width="stretch")
        return run

    def project_box(self):
        st.divider()
        try:
            data = json.dumps(self.read().to_dict(), indent=2)
            st.download_button("Save project", data, "project.json", "application/json",
                               width="stretch")
        except ValueError:
            pass
        st.file_uploader("Open project", type="json", key="upload")
        st.button("Load uploaded project", on_click=self.load, width="stretch")
        st.button("Reset to defaults", on_click=lambda: self.write(Project.defaults()),
                  width="stretch")

    def load(self):
        up = st.session_state.get("upload")
        if up is None:
            return
        try:
            self.write(Project.from_dict(json.load(up)))
        except (ValueError, KeyError, TypeError) as e:
            st.session_state.msg = f"Could not read the project file: {e}"

    def add(self):
        t = Tooth(f"Tooth {len(self.slots) + 1}", [(0, 0), (6, 0), (6, 8), (0, 8)], 1.0)
        self.slots.append(Slot(t))
        st.session_state.sel = len(self.slots) - 1

    def duplicate(self):
        t = copy.deepcopy(self.slots[st.session_state.sel].tooth)
        t.name = f"{t.name} copy"
        self.slots.append(Slot(t))
        st.session_state.sel = len(self.slots) - 1

    def remove(self):
        if len(self.slots) > 1:
            self.slots.pop(st.session_state.sel)
            st.session_state.sel = max(st.session_state.sel - 1, 0)

    def paste(self, slot: Slot):
        points = []
        try:
            for line in st.session_state.get(f"paste_{id(slot)}", "").splitlines():
                parts = [p for p in re.split(r"[\t;, ]+", line.strip()) if p]
                if parts:
                    x, y = (float(p) for p in parts[:2])
                    points.append((x, y))
        except ValueError:
            points = []
        if len(points) < 3:
            st.session_state.msg = "Paste at least 3 lines, each with an X and a Y number (no header)."
            return
        slot.reset(points)

    def teeth_tab(self):
        self.pull()
        left, right = st.columns(2)
        with left:
            c1, c2, c3 = st.columns(3)
            c1.button("Add tooth", on_click=self.add, width="stretch")
            c2.button("Duplicate", on_click=self.duplicate, width="stretch")
            c3.button("Remove", on_click=self.remove, width="stretch")

            i = st.selectbox("Tooth", range(len(self.slots)), key="sel",
                             format_func=lambda k: self.slots[k].tooth.name)
            s = self.slots[i]
            st.text_input("Name", value=s.tooth.name, key=f"name_{id(s)}")
            st.number_input("Corner radius (mm)", 0.0, 10.0, value=s.tooth.radius, step=0.1,
                            key=f"rad_{id(s)}", help="Rounds every corner. 0 keeps sharp corners.")
            st.caption("Outline vertices in order around the shape. Use the + row to add, "
                       "select a row and press Delete to remove.")
            edited = st.data_editor(s.frame, num_rows="dynamic", key=s.key, hide_index=True,
                                    width="stretch")
            s.tooth.points = [(float(x), float(y)) for x, y in edited.dropna().to_numpy()]
            with st.expander("Paste vertices from a spreadsheet"):
                st.text_area("One X Y pair per line", key=f"paste_{id(s)}", height=110)
                st.button("Replace vertices", on_click=self.paste, args=(s,))
            if "msg" in st.session_state:
                st.warning(st.session_state.pop("msg"))
        with right:
            fig = Figure(figsize=(5, 5))
            Report.draw_outline(fig.add_subplot(111), s.tooth, st.session_state.margin)
            fig.tight_layout()
            st.pyplot(fig)

    def run(self):
        try:
            project = self.read()
            project.check()
        except ValueError as e:
            st.sidebar.error(str(e))
            return
        bar = st.sidebar.progress(0.0, text="Starting")

        def progress(step: int, total: int, text: str):
            bar.progress(step / total, text=text)

        try:
            results = Engine.run(project, progress, lambda: False)
        finally:
            bar.empty()
        polys = project.polygons()
        st.session_state.results = dict(results=results, polys=polys, names=list(polys),
                                        params=project.params)
        st.toast("Done. Open the Results tab.")

    def results_tab(self):
        r = st.session_state.results
        if r is None:
            st.info("Press Run packing in the sidebar.")
            return
        names, polys, results, params = r["names"], r["polys"], r["results"], r["params"]
        summary = Report.summary(results, names)
        best = max(summary, key=lambda s: s["mean_cov"])
        bad = sum(s["violations"] for s in summary)
        text = (f"Best mean coverage: {' '.join(best['method'].split())} at {best['mean_cov']:.1f} %. "
                f"Constraint violations: {bad}.")
        (st.success if bad == 0 else st.warning)(text)

        pick = st.selectbox("Show", ["All teeth"] + names)
        only = None if pick == "All teeth" else pick
        fig = Figure(figsize=(9, 4) if only else (2.4 * len(names), 8.0))
        Report.figure(fig, polys, results, params, only)
        st.pyplot(fig)

        st.subheader("Summary per method")
        st.dataframe(pd.DataFrame(summary).rename(columns=dict(
            method="Method", stones="Stones", mean_cov="Mean coverage %", cov_std="Coverage std",
            worst_hole="Worst hole (mm)", violations="Violations")), hide_index=True)
        rows = pd.DataFrame(Report.rows(results, names))
        st.subheader("Per tooth")
        st.dataframe(rows, hide_index=True)

        big = Figure(figsize=(2.4 * len(names), 8.0))
        Report.figure(big, polys, results, params)
        buf = io.BytesIO()
        big.savefig(buf, format="png", dpi=120)
        c1, c2 = st.columns(2)
        c1.download_button("Download CSV", rows.to_csv(index=False), "gem_pack_metrics.csv", "text/csv",
                           width="stretch")
        c2.download_button("Download image", buf.getvalue(), "gem_pack.png", "image/png",
                           width="stretch")

    def render(self):
        st.title("Gem pattern packing")
        st.caption("Demo on synthetic tooth outlines. Constraint values are assumptions, not final fitment rules.")
        run = self.sidebar()
        tab_teeth, tab_results = st.tabs(["Teeth", "Results"])
        with tab_teeth:
            self.teeth_tab()
        with st.sidebar:
            self.project_box()
        if run:
            self.run()
        with tab_results:
            self.results_tab()


if __name__ == "__main__":

    App().render()
