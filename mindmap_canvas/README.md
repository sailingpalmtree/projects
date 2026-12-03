# Mindmap Canvas

A separate Python/Flask + SQLite app for editable, nested mind maps. The browser
canvas uses React Flow; Flask serves the compiled frontend, so no Node process
or external CDN is required at runtime. The PR review dashboard is unchanged.

## Run in Docker

From this directory:

```bash
docker compose up --build -d
docker compose ps
```

Open **`http://localhost:5080`**.

- The runtime base is **Ubuntu 26.04 LTS**, with Flask and Gunicorn.
- The container runs as a non-root user with a read-only root filesystem.
- SQLite lives at `/data/canvases.sqlite3` in the `mindmap-data` named volume.
- `docker compose down` stops the app **without deleting saved canvases**.
- **Do not use `docker compose down -v` unless you intend to delete the database.**
- Only loopback is published. This does **not** open access on the LAN.
- There is no login or per-user isolation. All tabs accessing an instance share
  its saved canvases. Do not expose it to an untrusted network without adding
  authentication and a properly configured reverse proxy.

```bash
docker compose logs --tail=100 mindmap
docker compose restart mindmap
docker compose down
```

## Editor

- **New / saved-canvases dropdown:** create or load separate canvases. The most
  recently saved canvas opens at startup. With no saved canvases, an editable
  architecture example opens.
- **Add boxes:** drag the sidebar palette onto the canvas, click **+ Box**, or
  double-click blank canvas.
- **Move/nest:** drag boxes. Dropping a box's center into another box's content
  area nests it; dropping outside detaches it. The inspector's **Parent box**
  selector is an exact alternative. Containers grow to accommodate children.
  Moving a parent moves its descendants. Cycles and nesting over 20 levels are
  rejected.
- **Resize:** select a box and drag its corners, or edit expanded size/position
  in the inspector. Child coordinates are relative to their parent.
- **Titles:** editable in the inspector; maximum 160 characters.
- **Element IDs:** new boxes and arcs use lowercase, hyphenated title-based IDs,
  such as `api-gateway`, `api-gateway-01`, and `api-gateway-02`. The title portion
  is limited to 32 characters; accents are simplified, and titles with no ASCII
  words use `box` or `arc`. Collisions across boxes and arcs get two-digit suffixes
  (widening only beyond 99). Editing a title updates its ID and all child/arc
  references together, with undo/redo support. Existing/imported IDs remain
  unchanged until their titles are edited; Save and Export preserve those IDs.
- **Descriptions:** up to 10,000 characters per box. Text wraps and scrolls
  *inside* the box. The **Description** toggle hides/reveals it independently of
  labels, attributes, and children, without changing the text or box size.
  Its state is saved to SQLite and JSON. **Add description inside** creates a nested box titled
  “Description”, useful for long notes that can be hidden with the parent's
  collapse control.
- **Fill colors:** choose Sage, Mist, Sand, Blush, Stone, Lavender, Peach, Olive,
  Seafoam, or Clay in the inspector. These muted pastel fills are saved per box,
  independently of labels, and preserved in JSON import/export.
- **Labels:** editable short text, at most 32 per element and 60 characters each.
  Case-insensitive duplicates are normalized. Labels appear inside boxes.
  **Choose an existing label** offers labels already used anywhere on this
  canvas, excluding those already assigned to the selected box or arc. You can
  still type a new label; new labels become available immediately elsewhere.
- **Attributes:** boxes and arcs hold up to 32 key/value pairs. For example,
  `priority: high`, `owner: Platform team`, or `kpi: Throughput, Stability`.
  Keys are case-insensitive (stored lowercase); keys and individual values are
  limited to 60 and 160 characters respectively.
- **Attribute choices:** define canvas-wide fields and allowed values. `priority`
  starts with `high`, `medium`, and `low`. Enable **Allow multiple values** for a
  field such as `KPI` to assign several choices to any box or arc. Use **Add a
  value…** to select each choice; selections appear as removable chips, without
  Ctrl-clicking. Removing the last selection removes that attribute.
  Other fields remain single-select or free text. Define up to 24 fields, with
  up to 50 choices/selections each.
  Existing assignments are validated when changing choice sets: remove an
  in-use option or turn off multiple values only after reassigning affected
  elements. Turning on multiple values preserves existing single selections.
  Deleting an entire definition preserves existing assignments as editable free
  text, including lists. Save, load, undo/redo, and JSON preserve all selections.
- **Links:** add an attribute named `link` with an HTTP/HTTPS URL. A final path
  segment matching a ticket key, such as `PROJECT-12345`, is shown as just that
  clickable ID, without the `link:` prefix. Query strings and fragments stay in
  the destination URL, not the caption. Links open in a new tab and show their
  full URL on hover. URLs under other attribute keys also become clickable;
  ordinary text and unsafe URL schemes remain plain text. Full URLs remain
  editable and are preserved by SQLite and JSON.
- **Connect:** drag between connector dots, or use **Connect boxes** and click
  a source and destination. Arcs have editable titles, labels, and attributes.
  Multiple arcs between the same boxes are allowed; self-connections are not.
- **Collapse:** every box has a header control, including nested and childless
  boxes. It reduces the box to its title and hides its details and descendants,
  while preserving its expanded size and children's own collapse states. The
  **Labels & attributes** control independently collapses metadata, including
  on arcs. Neither operation discards data. Arcs connected to collapsed children
  are hidden, not silently rerouted.
  A small nested-box icon and separate child count in the upper-right indicate
  direct children, even when collapsed or filtered out. The **−**/**+** control
  collapses/expands the box; its symbol is not part of the child count.
- **Navigate:** drag background to pan, scroll to zoom, or use Fit view and the
  minimap. Outline and Inspector can be toggled for more canvas space.
- **Fit to contents:** use the ⤢ button in an expanded container's header, or
  **Fit to contents** in its Inspector. The frame shrinks or grows around all
  nested boxes in their current expanded/collapsed states, with padding. It
  includes expanded descendants even if they overflow an intermediate frame,
  and ignores label/depth filters so clearing a filter won't leave boxes outside.
  Contents keep their canvas positions; the frame moves left/up only when needed
  to enclose them below its heading and description. Manual corner/numeric
  resizing remains available, even when children overflow. Fitting is undoable
  and its dimensions are included in Save and JSON export.
- **Undo/redo:** buttons or Ctrl+Z and Ctrl+Shift+Z. Delete removes the
  selected element; deleting a container also deletes its subtree and attached
  arcs, after confirmation.
- **Copy/paste:** select a box, then Ctrl+C and Ctrl+V. The copy retains its
  content, colors, attributes, size, collapse states, nested children, and
  internal connections; connections to outside boxes are not duplicated.
  The copied root gets ` copy` appended to its title (within the 160-character
  limit), fresh title-based IDs, and a 24-pixel diagonal offset. Repeated pastes
  get further offsets and unique IDs. A nested copy stays in the same parent if
  that parent still exists. Each paste is one undoable edit.
  Text fields keep normal copy/paste. The box clipboard is local to the current
  canvas and clears on loading, importing, starting another canvas, or refreshing.

### Label filtering

**Include all** requires every selected label; it does **not** require the labels
to be an exclusive set:

```text
Include: backend, critical
  backend + critical + owner:platform  -> shown
  backend only                        -> hidden
```

**Exclude any** hides an element matching any selected excluded label.
**Exclusion takes precedence**, and an empty include selection includes all.
Matching is case-insensitive and exact, not substring matching.

Filtering uses each box's or arc's own **labels**, not its title, attributes,
parent's labels, or description. Nonmatching parent containers are hidden;
matching children retain their world positions under their nearest visible
ancestor. This avoids showing nonmatching “context” elements as exceptions to
the ALL rule. An arc must itself match and have two visible endpoints.

Explicit collapse settings and **Visible nesting depth** still apply. Hidden
elements remain editable through the outline and are never deleted by filters.
Export and Save always include the **entire** canvas, not just visible elements.

### Persistence

**Save** explicitly creates or updates a SQLite record. **Save copy** creates a
separate record; edit its name if you want a distinct name in the picker.
Ctrl+S also saves. There is an unsaved indicator and a warning before closing,
loading, importing, or starting a different canvas with unsaved work.
After a successful save, the **Save** button briefly says **Saved successfully**
in a smaller font. Its entire fill acts as a time-remaining bar, receding over
3 seconds before the button returns to **Save**. There is no numeric timer.
Saving again restarts the progress.
The button stays the same size in every state, so no banner appears and the
canvas does not shift. New edits clear the confirmation immediately.
Screen readers hear “Saved to SQLite” once; reduced-motion mode keeps the
success text and a static fill without animation. Errors and other informational
messages remain separate, dismissible notices and do not auto-dismiss.

Saves use revisions for conflict detection, not a browsable version history:
only the latest document is stored in each record. A stale tab gets a conflict
instead of overwriting another tab. **Reload saved** loads the latest version of
the current saved canvas, including newer saves from other tabs. It replaces the
open canvas and clears undo/redo history; discarding unsaved edits requires
confirmation. Use **Save copy** or **Export JSON** first to retain those edits.
Edits made while a save request is in flight are not overwritten by its response.
There is no real-time collaboration, automatic merge, or automatic save.

**Delete saved** permanently deletes only the current canvas's database record
after confirmation, not other canvases or separately saved copies. The open
document, including all unsaved edits, remains as an unsaved copy. There is no
older saved revision to fall back to and deletion cannot be undone. Deletion is
blocked if another tab has saved a newer revision; reload first.
Both SQLite buttons have hover tooltips explaining their scope and effects.

### JSON

- **Export JSON** downloads all content, attribute definitions, colors, positions,
  expanded sizes, nesting/collapse settings, label filters, and viewport.
- **Import** validates a JSON file and opens it as a new, unsaved canvas. It never
  silently replaces a saved database record.
- **JSON format** shows an importable example and explains the fields.
- [`example.json`](example.json) is the source example. Missing optional fields
  are filled during validation, including descriptions and attributes.

The version-1 format is independent of React Flow internals. Important fields:

```json
{
  "version": 1,
  "name": "My canvas",
  "attribute_definitions": {
    "priority": ["high", "medium", "low"],
    "kpi": {"values": ["Throughput", "Stability"], "multiple": true}
  },
  "nodes": [{
    "id": "service",
    "title": "Service",
    "description": "Longer notes can go here.",
    "description_collapsed": false,
    "labels": ["backend", "critical", "other"],
    "attributes": {"priority": "high", "owner": "Platform", "kpi": ["Throughput", "Stability"]},
    "parent_id": null,
    "position": {"x": 100, "y": 80},
    "size": {"width": 280, "height": 240},
    "collapsed": false,
    "labels_collapsed": false,
    "color": "teal"
  }],
  "edges": [],
  "viewport": {"x": 0, "y": 0, "zoom": 1},
  "filters": {"include": [], "exclude": [], "max_depth": null}
}
```

Arc fields: `id`, `source`, `target`, `source_handle`, `target_handle`, `title`,
`labels`, `attributes`, `labels_collapsed`. Handles are `top`, `right`, `bottom`,
or `left`. IDs are 1–80 letters, digits, underscores, or hyphens. Exported data
does not include SQLite record IDs, revisions, or history.

Limits: 1,000 boxes, 3,000 arcs, 4 MiB requests/imports, 20 nesting levels. Invalid
versions, unknown fields, duplicate IDs, cycles, missing endpoints, invalid
attribute values, and non-finite coordinates are rejected with readable errors.

## Development without Docker

Python 3.10+ and Node 24 are suitable. From the repository root:

```bash
python3 -m venv mindmap_canvas/.venv
mindmap_canvas/.venv/bin/pip install -r mindmap_canvas/requirements-dev.txt
cd mindmap_canvas/frontend
npm ci
npm run build
cd ../..
mindmap_canvas/.venv/bin/python -m mindmap_canvas
```

Default database: `mindmap_canvas/instance/canvases.sqlite3`. Override with
`MINDMAP_DATABASE`. The development server binds `127.0.0.1:5080`, without debug
mode. `PORT`, `MINDMAP_HOST`, and `MINDMAP_TRUSTED_HOSTS` are configurable;
changing a bind address alone is **not** a complete secure LAN deployment.

For hot-reload frontend work, run `npm run dev` in `frontend/` alongside the
Python backend; Vite proxies `/api` to port 5080. Production uses the built bundle
and same-origin API, not Vite.

### Tests

From the repository root:

```bash
mindmap_canvas/.venv/bin/python -m pytest mindmap_canvas/tests -q
cd mindmap_canvas/frontend
npm test
npm run build
```

Browser checks use a running app, Playwright, and installed Chrome/Chromium:

```bash
# From mindmap_canvas/, after starting Docker or the development server:
.venv/bin/python -m pytest e2e/browser_checks.py -q
```

Set `MINDMAP_TEST_URL` or `WEB_APP_DRIVER_BROWSER` to override the target or browser.
These checks create uniquely named disposable canvases and remove their records
after each test. They cover editing, colors, long nested descriptions, choices,
ALL/ANY filtering, collapse/depth, dragging, connections, undo, JSON round-trips,
revision conflicts, and edits made during an in-flight save.

The manifest and scenario in `e2e/` also support the local `web-app-driver`
screenshot harness when installed.

## Backup

Export JSON for a portable per-canvas backup. For a consistent full-database
backup, use SQLite's backup API rather than copying a live WAL database file:

```bash
docker compose exec mindmap python3 -c \
  "import sqlite3; s=sqlite3.connect('/data/canvases.sqlite3'); d=sqlite3.connect('/data/backup.sqlite3'); s.backup(d); d.close(); s.close()"
docker compose cp mindmap:/data/backup.sqlite3 ./mindmap-backup.sqlite3
```

Keep backups outside the container volume. Restore only while the app is stopped;
restore ownership to UID/GID 10001 and do not retain stale `-wal`/`-shm` files from
a different database snapshot.
