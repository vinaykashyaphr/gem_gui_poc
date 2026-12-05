# Gem pattern packing: user guide

This web app places round stones on tooth outlines and compares three packing methods. Open the link in any browser. Nothing needs to be installed. All dimensions are in millimetres.

The teeth in the demo are synthetic, and the constraint values are assumptions. Replace them with the real fitment rules.

## Quick start

1. Open the app. If you see a "wake up" button, press it and wait a few seconds.
2. Press **Run packing** in the left sidebar.
3. Open the **Results** tab to see the comparison.

## The screen

- **Left sidebar**: the rules, the lattice search options, and the buttons for running and saving.
- **Teeth tab**: where tooth outlines are viewed and edited.
- **Results tab**: the image, tables and downloads.

## Sidebar

### Fitment rules (mm)

| Field | Meaning |
|---|---|
| Standard stone diameter | Diameter of the main round stone. The hex pattern is built from it. |
| Smaller stone sizes | Smaller diameters used to fill leftover space, separated by commas. The largest that fits is used first. Values at or above the standard are ignored. |
| Gap between stones | Minimum clear distance between two stones. |
| Margin to outline | Minimum clear distance between a stone and the tooth edge. |
| Search resolution | How finely free space is searched. Smaller is more exact but slower. |

Hover over the small question mark next to a field for a short tip.

### Lattice search (C)

| Field | Meaning |
|---|---|
| Also search lattice angle | Also rotates the pattern from 0 to 60 degrees. Slower, and may pack better. |
| Angle step (deg) | Degrees between tried angles. |
| Offset grid | Number of pattern positions tried along each direction. |
| Candidates to fill | Number of best patterns that receive the gap fill. |

### Buttons

- **Run packing**: starts the calculation. A progress bar shows the current step.
- **Save project**: downloads your rules and tooth outlines as a file.
- **Open project** and **Load uploaded project**: choose a saved file, then press Load.
- **Reset to defaults**: restores the demo rules and teeth.

## Teeth tab

Each tooth is an outline made of corner points (vertices), plus an optional corner radius.

- **Add tooth**, **Duplicate** and **Remove** manage the list. At least one tooth must stay.
- **Tooth**: choose which tooth to edit.
- **Name**: must be unique.
- **Corner radius (mm)**: rounds every corner of the outline. Use 0 for sharp corners.
- **Vertex table**: click a cell and type a number. Click the empty bottom row to add a vertex. To delete one, tick its row on the left and press the Delete key.
- **Paste vertices from a spreadsheet**: open this section, paste one `X Y` pair per line (no header row, dot as decimal sign), then press **Replace vertices**. Copying two columns from Excel works.

Enter the vertices in order around the shape, in either direction. The outline must not cross itself.

The **outline preview** on the right updates as you edit. Dots are numbered like the table rows. The dashed line is the limit stones may not cross (the margin).

## Results tab

After a run, the top of the tab names the best method and the number of constraint violations.

**Show** switches between all teeth and a single tooth. White circles are standard stones and blue circles are smaller ones. Hover over the image and use the expand button to see it larger.

| Method | What it does |
|---|---|
| A anchored lattice | Hex pattern starting at one wall, stopping where the last whole stone fits. |
| B + gap fill | A, then leftover space filled with smaller stones. |
| C + lattice search | The pattern position (and optionally angle) is searched, then the same gap fill is applied. |

**Summary per method**: total stones, mean coverage, spread of coverage, worst bare hole and violations.

**Per tooth**: stones, standard and small counts, coverage %, largest bare hole and violations.

- *Coverage* is the stone area as a percentage of the tooth area.
- *Largest bare hole* is the diameter of the biggest empty circle left.
- *Violations* counts stones that break the margin or gap rules. Every result is checked geometrically, and the value should be 0.

**Download CSV** saves the per-tooth table. **Download image** saves a picture of all teeth and methods.

## Tips

- The first run after opening can take a few seconds longer.
- Angle search is the slowest option. For a quick check, leave it off or use a small offset grid.
- Edits stay while the page is open. Use **Save project** to keep them, because refreshing the page restores the demo teeth.
