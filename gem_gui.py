import copy
import math
import os
import re
import sys

os.environ.setdefault("QT_API", "pyside6")

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSpinBox, QSplitter, QTableWidget,
    QTableWidgetItem, QTabWidget, QToolBar, QVBoxLayout, QWidget,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure

from gem_core import Cancelled, Engine, Params, Project, Report, Search, Teeth, Tooth


def spin(lo: float, hi: float, step: float, decimals: int, tip: str) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(lo, hi)
    box.setSingleStep(step)
    box.setDecimals(decimals)
    box.setToolTip(tip)
    return box


def fmt(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".")


def fill(table: QTableWidget, headers: list, rows: list, red_col: int = -1):
    table.clear()
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            item = QTableWidgetItem(f"{v:.2f}" if isinstance(v, float) else str(v))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if c > 1 or (c == 1 and not isinstance(v, str)):
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if c == red_col and v > 0:
                item.setForeground(QColor("#c0392b"))
            table.setItem(r, c, item)
    table.resizeColumnsToContents()
    table.horizontalHeader().setStretchLastSection(True)


class ParamsPanel(QGroupBox):

    def __init__(self):
        super().__init__("Fitment rules (mm)")
        self.d_std = spin(0.1, 20.0, 0.05, 3, "Diameter of the standard round stone used in the hex lattice.")
        self.sizes = QLineEdit()
        self.sizes.setToolTip("Smaller diameters for gap filling, separated by commas. "
                              "Largest that fits is used first. Sizes above the standard are ignored.")
        self.gap = spin(0.0, 5.0, 0.01, 3, "Minimum clear distance between two stones.")
        self.margin = spin(0.0, 5.0, 0.01, 3, "Minimum clear distance between a stone and the tooth outline.")
        self.res = spin(0.005, 0.2, 0.005, 3, "Raster cell size for free-space search. "
                        "Smaller is more exact but slower.")

        form = QFormLayout(self)
        form.addRow("Standard stone diameter", self.d_std)
        form.addRow("Smaller stone sizes", self.sizes)
        form.addRow("Gap between stones", self.gap)
        form.addRow("Margin to outline", self.margin)
        form.addRow("Search resolution", self.res)
        self.write(Params())

    def read(self) -> Params:
        try:
            sizes = [float(s) for s in re.split(r"[,;\s]+", self.sizes.text().strip()) if s]
        except ValueError:
            raise ValueError("Stone sizes must be numbers separated by commas.")
        return Params(self.d_std.value(), sizes, self.gap.value(), self.margin.value(), self.res.value())

    def write(self, p: Params):
        self.d_std.setValue(p.d_std)
        self.sizes.setText(", ".join(f"{d:g}" for d in p.sizes))
        self.gap.setValue(p.gap)
        self.margin.setValue(p.margin)
        self.res.setValue(p.res)


class SearchPanel(QGroupBox):

    def __init__(self):
        super().__init__("Lattice search (method C)")
        self.angles = QCheckBox("Also search lattice angle")
        self.angles.setToolTip("Rotates the lattice from 0 to 60 degrees. Slower, may pack better.")
        self.step = spin(1.0, 30.0, 1.0, 1, "Angle step in degrees.")
        self.grid = QSpinBox()
        self.grid.setRange(2, 40)
        self.grid.setToolTip("Offsets tried per axis. Candidates = grid x grid per angle.")
        self.top_k = QSpinBox()
        self.top_k.setRange(1, 30)
        self.top_k.setToolTip("Best lattice candidates that receive the gap fill.")

        form = QFormLayout(self)
        form.addRow(self.angles)
        form.addRow("Angle step (deg)", self.step)
        form.addRow("Offset grid", self.grid)
        form.addRow("Candidates to fill", self.top_k)
        self.write(Search())

    def read(self) -> Search:
        return Search(self.angles.isChecked(), self.step.value(), self.grid.value(), self.top_k.value())

    def write(self, s: Search):
        self.angles.setChecked(s.angles)
        self.step.setValue(s.step)
        self.grid.setValue(s.grid)
        self.top_k.setValue(s.top_k)


class TeethPanel(QWidget):

    changed = Signal()

    def __init__(self):
        super().__init__()
        self.teeth: list = []
        self.current = -1
        self.loading = False

        self.names = QListWidget()
        self.names.setMaximumHeight(130)
        self.names.currentRowChanged.connect(self.select)

        self.name = QLineEdit()
        self.name.textEdited.connect(self.rename)
        self.radius = spin(0.0, 10.0, 0.1, 2, "Rounds every corner of the outline by this radius. 0 keeps sharp corners.")
        self.radius.valueChanged.connect(self.commit)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["X (mm)", "Y (mm)"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemChanged.connect(self.edited)

        top = QHBoxLayout()
        for text, slot in (("Add tooth", self.add_tooth), ("Duplicate", self.duplicate),
                           ("Remove", self.remove_tooth)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            top.addWidget(b)

        low = QHBoxLayout()
        for text, slot in (("Add vertex", self.add_vertex), ("Remove vertex", self.remove_vertex),
                           ("Paste from clipboard", self.paste)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            low.addWidget(b)

        form = QFormLayout()
        form.addRow("Name", self.name)
        form.addRow("Corner radius", self.radius)

        layout = QVBoxLayout(self)
        layout.addWidget(self.names)
        layout.addLayout(top)
        layout.addLayout(form)
        layout.addWidget(self.table)
        layout.addLayout(low)

    def current_tooth(self) -> Tooth | None:
        if 0 <= self.current < len(self.teeth):
            return self.teeth[self.current]
        return None

    def load(self, teeth: list):
        self.teeth = teeth
        self.refresh(0)

    def refresh(self, row: int):
        row = min(row, len(self.teeth) - 1)
        self.names.blockSignals(True)
        self.names.clear()
        for t in self.teeth:
            self.names.addItem(t.name)
        self.names.setCurrentRow(row)
        self.names.blockSignals(False)
        self.select(row)

    def select(self, row: int):
        self.current = row
        self.loading = True
        t = self.current_tooth()
        if t is not None:
            self.name.setText(t.name)
            self.radius.setValue(t.radius)
            self.table.setRowCount(len(t.points))
            for i, (x, y) in enumerate(t.points):
                self.table.setItem(i, 0, QTableWidgetItem(fmt(x)))
                self.table.setItem(i, 1, QTableWidgetItem(fmt(y)))
        else:
            self.name.clear()
            self.table.setRowCount(0)
        self.loading = False
        self.changed.emit()

    def commit(self):
        t = self.current_tooth()
        if self.loading or t is None:
            return
        t.radius = self.radius.value()
        t.points = [(float(self.table.item(i, 0).text()), float(self.table.item(i, 1).text()))
                    for i in range(self.table.rowCount())]
        self.changed.emit()

    def rename(self, text: str):
        t = self.current_tooth()
        if t is None:
            return
        t.name = text
        self.names.item(self.current).setText(text)
        self.changed.emit()

    def edited(self, item: QTableWidgetItem):
        if self.loading or self.current_tooth() is None:
            return
        try:
            value = float(item.text().strip().replace(",", "."))
            if not math.isfinite(value):
                raise ValueError
        except ValueError:
            value = self.current_tooth().points[item.row()][item.column()]
        self.loading = True
        item.setText(fmt(value))
        self.loading = False
        self.commit()

    def add_tooth(self):
        n = len(self.teeth) + 1
        self.teeth.append(Tooth(f"Tooth {n}", [(0, 0), (6, 0), (6, 8), (0, 8)], 1.0))
        self.refresh(len(self.teeth) - 1)

    def duplicate(self):
        t = self.current_tooth()
        if t is None:
            return
        copy_ = copy.deepcopy(t)
        copy_.name = f"{t.name} copy"
        self.teeth.append(copy_)
        self.refresh(len(self.teeth) - 1)

    def remove_tooth(self):
        if self.current_tooth() is None:
            return
        self.teeth.pop(self.current)
        self.refresh(max(self.current - 1, 0))

    def add_vertex(self):
        t = self.current_tooth()
        if t is None:
            return
        t.points.append(t.points[-1] if t.points else (0.0, 0.0))
        self.select(self.current)
        self.table.setCurrentCell(len(t.points) - 1, 0)

    def remove_vertex(self):
        t = self.current_tooth()
        row = self.table.currentRow()
        if t is None or row < 0:
            return
        t.points.pop(row)
        self.select(self.current)
        if t.points:
            self.table.setCurrentCell(min(row, len(t.points) - 1), 0)

    def paste(self):
        t = self.current_tooth()
        if t is None:
            return
        points = []
        try:
            for line in QApplication.clipboard().text().splitlines():
                parts = [p for p in re.split(r"[\t;, ]+", line.strip()) if p]
                if parts:
                    x, y = (float(p) for p in parts[:2])
                    points.append((x, y))
        except ValueError:
            points = []
        if len(points) < 3:
            QMessageBox.warning(self, "Paste", "The clipboard needs at least 3 lines, "
                                "each with an X and a Y number (no header row).")
            return
        t.points = points
        self.select(self.current)


class Worker(QThread):

    progress = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, project: Project):
        super().__init__()
        self.project = project
        self.stopped = False

    def stop(self):
        self.stopped = True

    def run(self):
        try:
            results = Engine.run(self.project, self.progress.emit, lambda: self.stopped)
            self.done.emit(results)
        except Cancelled:
            self.failed.emit("Run cancelled.")
        except Exception as e:
            self.failed.emit(str(e))


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Gem pattern packing")
        self.resize(1350, 820)

        self.results: dict | None = None
        self.polys: dict = {}
        self.params_used: Params | None = None
        self.worker: Worker | None = None

        self.params_panel = ParamsPanel()
        self.search_panel = SearchPanel()
        self.teeth_panel = TeethPanel()
        self.teeth_panel.load(Teeth.defaults())

        rules = QWidget()
        box = QVBoxLayout(rules)
        box.addWidget(self.params_panel)
        box.addWidget(self.search_panel)
        box.addStretch()

        self.left = QTabWidget()
        self.left.addTab(rules, "Rules")
        self.left.addTab(self.teeth_panel, "Teeth")

        self.fig_outline = Figure()
        self.canvas_outline = FigureCanvasQTAgg(self.fig_outline)
        outline = QWidget()
        box = QVBoxLayout(outline)
        box.addWidget(NavigationToolbar2QT(self.canvas_outline, self))
        box.addWidget(self.canvas_outline)

        self.headline = QLabel("Press Run to pack the teeth.")
        self.headline.setWordWrap(True)
        self.pick = QComboBox()
        self.pick.currentIndexChanged.connect(self.draw_result)
        self.fig_result = Figure()
        self.canvas_result = FigureCanvasQTAgg(self.fig_result)
        image = QWidget()
        box = QVBoxLayout(image)
        top = QHBoxLayout()
        top.addWidget(self.headline, 1)
        top.addWidget(QLabel("Show"))
        top.addWidget(self.pick)
        box.addLayout(top)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.canvas_result)
        box.addWidget(NavigationToolbar2QT(self.canvas_result, self))
        box.addWidget(self.scroll, 1)

        self.summary_table = QTableWidget()
        self.detail_table = QTableWidget()
        tables = QSplitter(Qt.Orientation.Vertical)
        for title, table in (("Summary per method", self.summary_table),
                             ("Per tooth", self.detail_table)):
            part = QWidget()
            box = QVBoxLayout(part)
            box.addWidget(QLabel(title))
            box.addWidget(table)
            tables.addWidget(part)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)

        self.right = QTabWidget()
        self.right.addTab(outline, "Outline")
        self.right.addTab(image, "Result image")
        self.right.addTab(tables, "Result tables")
        self.right.addTab(self.log, "Log")

        split = QSplitter()
        split.addWidget(self.left)
        split.addWidget(self.right)
        split.setSizes([420, 930])
        self.setCentralWidget(split)

        self.progress = QProgressBar()
        self.progress.setMaximumWidth(220)
        self.progress.setVisible(False)
        self.statusBar().addPermanentWidget(self.progress)

        bar = QToolBar()
        bar.setMovable(False)
        self.addToolBar(bar)
        self.act_run = bar.addAction("Run", self.start)
        self.act_run.setShortcut(QKeySequence("Ctrl+R"))
        self.act_cancel = bar.addAction("Cancel", self.cancel)
        self.act_cancel.setEnabled(False)
        bar.addSeparator()
        bar.addAction("Open project", self.open_project)
        bar.addAction("Save project", self.save_project)
        bar.addAction("Reset defaults", self.reset)
        bar.addSeparator()
        bar.addAction("Export CSV", self.export_csv)
        bar.addAction("Export image", self.export_image)

        self.teeth_panel.changed.connect(self.draw_outline)
        self.params_panel.margin.valueChanged.connect(self.draw_outline)
        self.draw_outline()

    def draw_outline(self):
        self.fig_outline.clear()
        t = self.teeth_panel.current_tooth()
        if t is not None:
            ax = self.fig_outline.add_subplot(111)
            Report.draw_outline(ax, t, self.params_panel.margin.value())
            self.fig_outline.tight_layout()
        self.canvas_outline.draw_idle()

    def draw_result(self):
        if self.results is None:
            return
        only = None if self.pick.currentIndex() <= 0 else self.pick.currentText()
        cols = 3 if only else len(self.polys)
        self.canvas_result.setMinimumSize(cols * 170, 560)
        Report.figure(self.fig_result, self.polys, self.results, self.params_used, only)
        self.canvas_result.draw_idle()

    def project(self) -> Project:
        project = Project(self.params_panel.read(), self.search_panel.read(),
                          copy.deepcopy(self.teeth_panel.teeth))
        project.check()
        return project

    def apply(self, project: Project):
        self.params_panel.write(project.params)
        self.search_panel.write(project.search)
        self.teeth_panel.load(project.teeth)

    def busy(self, flag: bool):
        self.left.setEnabled(not flag)
        self.act_run.setEnabled(not flag)
        self.act_cancel.setEnabled(flag)
        self.progress.setVisible(flag)

    def start(self):
        try:
            project = self.project()
        except ValueError as e:
            QMessageBox.warning(self, "Check inputs", str(e))
            return
        self.log.clear()
        self.log.appendPlainText("Run started.")
        self.busy(True)
        self.worker = Worker(project)
        self.worker.progress.connect(self.on_progress)
        self.worker.done.connect(lambda r: self.on_done(project, r))
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def cancel(self):
        if self.worker is not None:
            self.worker.stop()
            self.statusBar().showMessage("Cancelling after the current step...")

    def on_progress(self, step: int, total: int, text: str):
        self.progress.setMaximum(total)
        self.progress.setValue(step)
        self.statusBar().showMessage(text)
        self.log.appendPlainText(text)

    def on_failed(self, text: str):
        self.busy(False)
        self.statusBar().showMessage(text, 5000)
        self.log.appendPlainText(text)
        if text != "Run cancelled.":
            QMessageBox.critical(self, "Run failed", text)

    def on_done(self, project: Project, results: dict):
        self.busy(False)
        self.results = results
        self.polys = project.polygons()
        self.params_used = project.params
        names = list(self.polys)

        self.pick.blockSignals(True)
        self.pick.clear()
        self.pick.addItem("All teeth")
        self.pick.addItems(names)
        self.pick.blockSignals(False)
        self.draw_result()

        summary = Report.summary(results, names)
        fill(self.summary_table, ["Method", "Stones", "Mean coverage %", "Coverage std",
                                  "Worst hole (mm)", "Violations"],
             [list(s.values()) for s in summary], red_col=5)
        fill(self.detail_table, ["Tooth", "Method", "Stones", "Standard", "Small", "Coverage %",
                                 "Largest hole (mm)", "Violations"],
             [list(r.values()) for r in Report.rows(results, names)], red_col=7)

        best = max(summary, key=lambda s: s["mean_cov"])
        bad = sum(s["violations"] for s in summary)
        self.headline.setText(f"Best mean coverage: {' '.join(best['method'].split())} "
                              f"at {best['mean_cov']:.1f} %. Constraint violations: {bad}.")
        self.log.appendPlainText("Run finished.")
        self.statusBar().showMessage("Done", 5000)
        self.right.setCurrentIndex(1)

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open project", "", "Project (*.json)")
        if not path:
            return
        try:
            self.apply(Project.load(path))
        except (OSError, ValueError, KeyError, TypeError) as e:
            QMessageBox.warning(self, "Open project", f"Could not read the file:\n{e}")

    def save_project(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save project", "project.json", "Project (*.json)")
        if not path:
            return
        try:
            Project(self.params_panel.read(), self.search_panel.read(),
                    self.teeth_panel.teeth).save(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Save project", str(e))

    def reset(self):
        self.apply(Project.defaults())

    def export_csv(self):
        if self.results is None:
            QMessageBox.information(self, "Export CSV", "Run the packing first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "gem_pack_metrics.csv", "CSV (*.csv)")
        if path:
            Report.save_csv(path, Report.rows(self.results, list(self.polys)))

    def export_image(self):
        if self.results is None:
            QMessageBox.information(self, "Export image", "Run the packing first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export image", "gem_pack.png", "PNG (*.png)")
        if not path:
            return
        fig = Figure(figsize=(2.4 * len(self.polys), 8.0))
        Report.figure(fig, self.polys, self.results, self.params_used)
        fig.savefig(path, dpi=120)

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait()
        event.accept()


if __name__ == "__main__":

    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())