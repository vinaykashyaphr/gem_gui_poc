# Gem pattern packing tool

A desktop app that places round stones on tooth outlines and compares three packing methods. All inputs are entered in the app. All dimensions are in millimetres.

## Install

Python 3.10 or newer is needed.

```
pip install -r requirements.txt
python gem_gui.py
```

Both `gem_gui.py` and `gem_core.py` must stay in the same folder.

## Window overview

- **Toolbar**: Run (Ctrl+R), Cancel, Open project, Save project, Reset defaults, Export CSV, Export image.
- **Left side**: the inputs, in two tabs: *Rules* and *Teeth*.
- **Right side**: the outputs, in four tabs: *Outline*, *Result image*, *Result tables* and *Log*.

## Step 1: Rules tab

| Field | Meaning |
|---|---|
| Standard stone diameter | Diameter of the main round stone. The hex lattice is built from it. |
| Smaller stone sizes | Diameters used to fill leftover space, separated by commas. The largest that fits is used first. Values at or above the standard are ignored. |
| Gap between stones | Minimum clear distance between two stones. |
| Margin to outline | Minimum clear distance between a stone and the tooth edge. |
| Search resolution | Cell size of the free-space search. Smaller is more exact but slower. It must be at most a tenth of the standard diameter. |

**Lattice search (method C)**

| Field | Meaning |
|---|---|
| Also search lattice angle | Rotates the lattice from 0 to 60 degrees. Slower, and may pack better. |
| Angle step | Degrees between tried angles. |
| Offset grid | Lattice offsets tried per axis (grid x grid per angle). |
| Candidates to fill | Number of best lattice candidates that receive the gap fill. |

Hover over any field to see a short tip.

## Step 2: Teeth tab

Each tooth is an outline made of vertices (X, Y), plus an optional corner radius.

- **Add tooth / Duplicate / Remove** manage the list.
- **Name** must be unique.
- **Corner radius** rounds every corner of the outline. Use 0 for sharp corners.
- **Vertex table**: click a cell and type a number. Invalid text is reverted.
- **Add vertex / Remove vertex** change the row count. Remove deletes the selected row.
- **Paste from clipboard** replaces the vertices. It expects one `X Y` pair per line, with a dot as decimal sign and no header row. Copying two columns from Excel works.

Vertices describe the outline before rounding, in order around the shape (clockwise or counter-clockwise). The outline must not cross itself. The *Outline* tab shows the shape live: dots are numbered like the table rows, and the dashed line marks the limit that stones may not cross (the margin).

## Step 3: Run

Press **Run**. The inputs are checked first, and any problem is explained in a message box. A progress bar appears while packing. **Cancel** stops the run at the next safe point.

## Step 4: Read the results

**Result image** shows the three methods for the chosen tooth (or all teeth), with white stones for standard and blue for smaller ones. The line above it names the best method.

| Method | What it does |
|---|---|
| A anchored lattice | Hex lattice starting at one wall, stopping where the last whole stone fits. |
| B + gap fill | A, then leftover space filled with smaller stones. |
| C + lattice search | The lattice position (and optionally angle) is searched, then the same gap fill is applied. |

**Result tables**

- *Summary per method*: total stones, mean coverage, spread of coverage, worst bare hole, violations.
- *Per tooth*: stones, standard and small counts, coverage %, largest bare hole, violations.

Coverage is the stone area as a percentage of the tooth area. Largest bare hole is the diameter of the biggest empty circle left. **Violations** counts stones that break the margin or gap. Every result is re-checked geometrically, and the value should be 0. Any other value is shown in red.

## Saving and exporting

- **Save / Open project** stores rules, search options and teeth in a `.json` file.
- **Export CSV** writes the per-tooth table.
- **Export image** writes a PNG of all teeth and methods. The chart toolbar also has its own save button.

## Notes

- The default values are assumptions, not the client's rules. Replace them with the real fitment rules.
- The default *Irregular* tooth uses 40 vertices, so its numbers differ slightly from the earlier command-line script.
- Very fine resolution on a large outline uses a lot of memory and time. Increase the resolution value if the app feels slow.
- Method C with angle search is the slowest option. Raise the angle step or lower the grid for a quick check.

## Files

| File | Purpose |
|---|---|
| `gem_gui.py` | The app window. |
| `gem_core.py` | Packing engine, checks and reporting. Can be used without the GUI. |
| `requirements.txt` | Python packages needed. |
