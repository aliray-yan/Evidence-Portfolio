# Blueprint3D Studio

Turn an architectural drawing into a dimension-aware draft, review it against the original, and edit each component in 3D.

## Start the app

Node.js 22.12+ and Python 3.11+ are recommended. Setup installs the drawing reader into `backend/.venv` (about 320 MB) and changes nothing system-wide. From this folder:

```text
npm run setup
npm run dev
```

Open http://localhost:5173. On Windows, **Start-Blueprint3D.cmd** starts the studio and opens your supplied blueprint page. The local workspace saves projects, drawings and edits in this browser; no database, account or paid API is needed. Export JSON backups before clearing browser storage. Images up to 20 MB are accepted and stored at a reduced size; PDFs are limited to 3 MB in the local workspace. Projects can be deleted from the dashboard.

The development command starts the frontend and analysis service together. Text is read by RapidOCR, which runs on this computer; no separate OCR program is needed. Set `PYTHON_BIN` to use a different Python. Without the analysis service, sample plans, JSON import, editing and the explicitly labelled Basic wall draft remain available.

PDFs need no extra program. Only the first page is analyzed. PDF sources can be viewed in the editor's Reference tab; image sources also support the aligned Compare drawing overlay.

## Your supplied blueprint

Choose **Your blueprint → Open retraced project**. This creates an editable reference of map1 with:

- An interpreted 40′1½″ × 70′ plot, displayed as about 10.32 marla.
- 16 named spaces, including the bedroom, kitchen, drawing room, porch, driveway, service spaces and lounge.
- Readable printed dimensions, concave boundaries, a curved staircase and front steps.
- 12 door/arch/gate openings, six proposed windows and 20 proposed furniture objects.

**This reference is a manual retrace, not the automatic converter's output.** Its small plot-width fraction and approximate irregular boundaries need review. The drawing does not establish all window positions, door widths, stair heights or ceiling heights; those assumptions remain marked for checking. The editable file is `frontend/public/reference/map1-retraced.json`.

To exercise conversion separately, create a project and upload `map1.png`. Choose **Dimension-aware analysis**, set feet, and enter `40'-1½"` for width and `70` for length. The PNG test currently finds 15 spaces, most of them named; tiny or obscured labels, openings and irregular boundaries remain uncertain. The result comes from image strokes and text, without looking up the filename or substituting the retraced reference.

## Review and edit

1. Read the Drawing accuracy table and compare each footprint with the printed label.
2. In the 2D editor, choose Compare drawing to see the original underneath the geometry. Select walls to change endpoints or add openings; adjust floor dimensions and boundary points for irregular rooms.
3. Open 3D and use Plan view to check the layout. Choose Edit components, then click an object or choose it in the component list.
4. Move furniture using its drag arrows; change position, rotation, dimensions or color in the inspector. Duplicate or delete objects independently. Doors have editable offsets, sizes, swing, open angle and frame colors; windows have sill heights and frame colors. Floors, walls, stairs and columns also have separate properties.
5. Changes save automatically. Undo, redo, Save now and JSON export are available. Furniture edits persist through reload rather than being regenerated on every render.

Marla defaults to **272.25 sq ft**, with 225, 250 and custom standards per project. Changing the standard changes area display only. Changing plot width/length or total marla area explicitly resizes the layout and marks drawing dimensions for review. Geometry is stored in metres; feet, inches, centimetres and metres are display/input choices.

Cutaway mode visually shortens walls and openings; disable it or enter a room to see full heights. Stairs are visualized on the supplied level. Separate upper-floor plans are needed for a complete multi-level design. Room tours switch between room views rather than computing a continuous route through doors. Walk inside uses keyboard/mouse and wall collisions. Snapshots download as PNG; recordings use the browser's supported format, normally WebM in Chrome/Edge.

## Explore as a robot

Choose **Play as robot** in the 3D walkthrough. Walk with WASD or the arrow keys, run with Shift, jump with Space, drag to look around and scroll to zoom. On a touch screen, use the thumb stick and the jump button. Walls and furniture block the way, and each room you can reach has a battery to collect. Choosing a room in the list moves the robot there.

The textures and scanned models in `frontend/public/3d` are CC0 works from Poly Haven, listed in `CREDITS.txt` there.

## Four original test maps

Find them under Sample plans, in `frontend/public/samples`, or download their ZIP from the app.

| Map | Size | Bedrooms | Spaces |
| --- | --- | --- | --- |
| The city studio | 8 × 7 m | 1 | 4 |
| The family home | 12 × 10 m | 2 | 5 |
| The urban retreat | 6 × 12 m | 1 | 4 |
| The garden villa | 14 × 12 m | 3 | 6 |

Each includes PNG, printable SVG and exact editable JSON. Open a sample directly or import JSON for exact editing tests. Upload the PNG for recognition tests; the result remains a draft. Basic wall draft works best on these clean straight-wall samples and does not read labels or openings. Without a known width, basic mode uses a stated 12 m scale assumption. Dimension-aware analysis uses readable dimensions or asks for calibration instead of silently assuming plot size.

## Accuracy and supported geometry

Extraction straightens and evens out the image, separates walls from text and sheet borders, reads room names and feet/inches or metric dimensions, and finds doors and windows from gaps, swings and glazing lines. Printed sizes constrain rectangular footprints. The reader rejects malformed inch values and measurements exceeding the plot, and cross-checks perimeter labels against room-derived scale so a gate or dimension-chain segment is not automatically used as the whole plot.

A readable room size does not prove its location, shape, walls or openings are correct. Complex scans, diagonals, curved partitions, overlapping section lines and tiny text require review and manual correction. Proposed windows/furniture are design suggestions; detected door gaps are candidates. The supplied retrace provides a separate comparison for this difficult example. The app does not promise fully accurate automatic reconstruction from every raster plan.

## Optional server workspace

The default local workspace and OCR service work without PostgreSQL. For server storage:

1. Start PostgreSQL with `docker compose up -d`.
2. Copy `backend/.env.example` to `backend/.env` and configure the database.
3. Run `npm --prefix backend run migrate:up`.
4. Copy `frontend/.env.example` to `frontend/.env`, set `VITE_STORAGE_MODE=server`, and restart.

Server and browser storage are separate. Import/export JSON to transfer plans. Server mode is a local development setup without user authentication.

## Build and verify

```text
npm run build
npm test
npm --prefix frontend run lint
```

### Grade the reader

`evaluation/` draws test houses with known geometry (thick, hollow and blueprint-blue walls, a tilted phone photo, low resolution, a diagonal wall, metric and imperial sizes) and scores what the reader recovers out of 100: rooms 35, names 15, plot size 15, walls 20, doors 10, windows 5.

```text
backend/.venv/Scripts/python evaluation/blueprints.py OUTPUT_DIR --seeds 100-109
backend/.venv/Scripts/python evaluation/grade.py OUTPUT_DIR
```

On macOS and Linux the interpreter is `backend/.venv/bin/python`. December 2026 results: ten designed houses averaged 98.7 (lowest 97.1); ten random houses not used during development averaged 98.4 (lowest 95.1); the eight plans shipped with the app averaged 95.3 (lowest 88.8). These are clean computer-drawn plans, so expect less from real scans. The supplied `map1.png`, a 585-pixel scan, still comes out as a rough draft with unnamed and merged spaces.

Tests cover the four exact and synthetic raster plans, structural validation, collisions, source alignment, units/marla, independent furniture edits through JSON persistence, malformed new fields, API rejection, and OCR on the supplied architectural fixture. Python tests use `backend/.venv`; one legacy test is skipped without Tesseract. Database request tests use an isolated stub; live PostgreSQL was not available on the verification host.

Browser checks include dragging, undo/redo, saved opening colors and angles, marla changes without geometry changes, reload, source comparison, desktop/390 px layouts, snapshots and actual WebM recording. Results and captures are in `verification`.

`npm run reference:generate` regenerates the manual retrace and stages proposed objects. `npm run samples:generate` regenerates sample assets using optional sharp. Source geometry and generated assets are already included. Historical documents under `docs` may describe earlier versions.

Plans are for design visualization and app testing. Use checked architectural drawings for construction.
