# Fieldwork — Acadia edition

A local-first programming workshop built around **real Acadia National Park trails**.
The learner writes C++20 or Python, runs real programs, sees useful results, and
gradually builds a hiking toolkit. The application supplies the interface and map.

No account, tracking, streaks, grades, or parent dashboard. No AI subscription is
required to learn, run code, or use the authored guide.

## Start on a Mac

1. Install and start [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/).
   Choose the download matching the Mac's Apple silicon or Intel processor.
2. Copy this **entire folder** to the Mac.

To enable **Feedback for Dad**, create `.env` from `.env.example` if needed, then
set `FIELDWORK_FEEDBACK_TO` to the recipient's email address. This only tells the
app where to address the draft; it does not configure email sending or store an
email password. The button opens the computer's configured email app, where the
message can be reviewed, edited, given a screenshot attachment, and sent.

When `scripts/package.py` creates the portable ZIP, it copies only this feedback
recipient setting into the package. Other `.env` values, such as API keys, stay
out of the ZIP.

3. Double-click **`Start Fieldwork.command`**, or open Terminal in this folder:

   ```bash
   docker compose up --build -d
   ```

4. Open **http://localhost:8765**.

The first build downloads Ubuntu and its compiler packages; internet access is
needed for that build. Later starts reuse the images.

### Useful commands

Run these from Terminal while it is in the project folder:

```bash
docker compose up --build -d  # build or update the app, then start it
docker compose up -d          # start or resume without rebuilding
docker compose stop           # pause; saved work stays in the Docker volume
docker compose ps              # see whether the app containers are running
docker compose logs -f         # view live startup or error messages
```

After `up --build -d` finishes, refresh the browser at **http://localhost:8765**.
If the page still looks old, do a hard refresh with **Command–Shift–R**.
When using a Git clone, run `git pull` from the project folder to get the newest
files, then run `docker compose up --build -d`. If you copied the folder instead,
get the updated folder before rebuilding. Press **Ctrl–C** to stop watching logs;
that does not stop the app.

If the `.command` file lost its executable permission during transfer:

```bash
chmod +x "Start Fieldwork.command"
./"Start Fieldwork.command"
```

If port 8765 is already occupied, copy `.env.example` to `.env`, change
`FIELDWORK_PORT`, and restart with `docker compose up -d`. The web app binds only
to the local machine, intentionally not the LAN.

The images use **Ubuntu 24.04**, with no hard-coded CPU architecture. This build
was validated on Linux/amd64; physical Mac/arm64 validation has not been performed.
Docker Desktop builds for its local architecture. If compilation is killed under
memory pressure, give Docker Desktop more memory; roughly 3–4 GB is a reasonable
starting allocation for this app and the Docker VM.

## A suggested first session

Let the learner choose the route. Jordan Pond Path is the default; Ocean Path,
Cadillac Summit Loop, Jesup Path, and the rest of the snapshot are available.

1. Open the first mission in **The workshop**.
2. Predict what its starter function returns. Run it if curious.
3. Add each segment to `total`, then run the checks.
4. The learner's function now measures the **selected real trail**. Change trails
   and rerun to see a different result.
5. Stop at a working feature, or continue. Optional improvements are not unfinished
   requirements.

Do not require a Python introduction before C++. Both tracks are available, but
their drafts and progress are separate. All missions are unlocked.

## What is implemented

### A genuinely useful small outdoor app

- Real, bundled **NPS trail geometry**: 860 map features grouped into 219 named map
  entries in the initial snapshot.
- Interactive Acadia map, selectable trails, length filtering, and search.
- Clear distinction between **mapped geometry length** and official hike mileage.
- Live destination forecasts via Open-Meteo, with retrieval timestamps, local
  Eastern Time display, missing-data handling, and explicitly labeled stale caches.
- Private GPX track/route import, including optional elevations.
- GPX export that preserves separate track segments.
- A local field journal with editable notes, dates, trail associations, and
  checkable packing lists.
- Downloadable/mergeable backups. Backups do not overwrite existing drafts.
  Imported checkpoints retain progress and reflection but are labeled **restored**
  until the learner runs their checks again.

### Fifteen authored missions in both languages

1. Sum real trail segment distances.
2. Convert kilometres to miles.
3. Filter a trail collection.
4. Calculate ascent.
5. Model trails with types and structs/dataclasses; explain aliases.
6. Change originals through references/object mutation.
7. Implement an encapsulated backpack class.
8. Search forecast probabilities.
9. Validate export filenames.
10. Handle optional selection, pointers, and `nullptr`/`None`.
11. Explore ownership, lifetimes, RAII, and `unique_ptr` in C++; independent
    construction in Python, explicitly **not** a false ownership equivalence.
12. Sort without mutating the original.
13. Handle missing temperatures with `optional`/`None`.
14. Find connections in an unweighted practice graph using breadth-first search.
15. Publish the learner's trail finder into the real trail explorer.

Each has an explanation, concrete steps, executable boundary checks, a hint ladder,
an available worked solution, and an optional transfer problem.

The **open coding sandbox** also runs standalone C++/Python programs. It records
no course completion and imposes the same execution limits. Its temporary files
are discarded after each run; its source draft persists.

### Honest integration boundaries

This is a working first release, not an entire CS degree or a fully autonomous
curriculum generator.

- Missions 1–2 evaluate the learner's code against the selected real trail.
- Mission 3 uses actual library distances.
- Mission 4 uses imported GPX elevations when complete; otherwise it explicitly
  uses practice readings. Separate segments are not joined when summing ascent.
- Mission 8 uses a recently loaded forecast when available, otherwise explicitly
  labeled practice probabilities. Load a forecast, then rerun this mission.
- Mission 9 uses the selected trail's name.
- Mission 15 runs against the real library and can publish the names it returns
  in the explorer, persisting across restarts. Its initial authored contract uses
  a 5 km maximum. Rerun and publish again to include newly imported trails.
- Other missions are executable component exercises. They do **not** silently
  replace server code or install arbitrary learner code into the web process.
- Learner programs cannot make internet requests. The trusted web adapter fetches
  data, then passes bounded inputs into the isolated code runner.
- Later independent projects can connect more components, add another park via
  GPX, implement elevation smoothing, or develop a personalized ranking method.
  Those are not falsely marked as already completed lessons.

The scaffold is intentionally small and readable so the learner can eventually
inspect or extend it. There is no React build pipeline to learn first.

## Progress without pressure

- Drafts autosave to SQLite. A browser recovery copy helps if a request fails.
- A passing run separately saves the submitted source as a working checkpoint.
- Editing or failing a later run never erases that checkpoint.
- C++ and Python progress are tracked independently.
- Looking at hints is recorded as guidance, not penalized.
- Passing authored checks is not called mastery. The learner privately reflects:
  practicing, can explain independently, or applied elsewhere.
- Worked solutions are always available. No forced guessing loop.
- There is no parent-facing reporting or telemetry.

## Optional AI tutor

Without a key, the app clearly identifies its **built-in authored guide**. It can
explain the current mission, offer graduated hints, interpret common failure
categories, and show worked solutions. It does not pretend to be an LLM.

For open-ended contextual chat:

```bash
cp .env.example .env
# Edit .env; supply your own OPENAI_API_KEY.
docker compose up -d --force-recreate web
```

`OPENAI_MODEL` is configurable; the initial default is `gpt-4.1-mini`. It uses the
OpenAI Responses API directly, with `store: false` and a bounded response length.
Provider/account charges and data policies still apply; this is not a guarantee
of zero provider-side retention.

The learner must explicitly switch on cloud AI **for the current conversation**
before the app sends code, recent chat, and the latest check results. Journal
entries, imported GPX coordinates, and credentials are not added to tutor context.
Switching lessons/languages turns consent off. Historic cloud responses keep
their provenance.

Never put a key in frontend JavaScript, a screenshot, a backup, or a Git commit.
`.env` is ignored and excluded from Docker build contexts. Only the web container
receives it; the runner does not.

This optional live-provider path has mocked regression coverage. A paid live
request was not made during validation because no user API key was supplied.

## Map and weather sources

### National Park Service

Bundled file: `data/acadia_trails.geojson`.

Source:
https://mapservices.nps.gov/arcgis/rest/services/NationalDatasets/NPS_Public_Trails_Geographic/FeatureServer/0

The snapshot includes features for `UNITCODE='ACAD'` with
`PUBLICDISPLAY='Public Map Display'`. In this dataset most names live in
`MAPLABEL`, **not** `TRLNAME`. The application groups matching names without
inventing connecting segments. Retrieval time and source information are stored
in the GeoJSON and displayed in the field guide.

Refresh deliberately from the repository root:

```bash
python3 acadia_trail_lab/scripts/refresh_trails.py
docker compose -f acadia_trail_lab/compose.yaml up --build -d
```

The refresher rejects truncated responses or unexpectedly missing Acadia names.
Refreshing does not update current conditions automatically.

### Basemap

Leaflet 1.9.4 is vendored locally with its BSD license. Online map tiles are
© OpenStreetMap contributors:

- https://www.openstreetmap.org/copyright
- https://operations.osmfoundation.org/policies/tiles/

There is no tile prefetching or bulk/offline tile download feature. A visible
switch disables the online base map; the bundled vector trail geometry still
works. **This is not a full offline navigation map.**

### Forecast

Open-Meteo: https://open-meteo.com/

The adapter uses its free noncommercial API and credits the provider in the UI.
If repurposing this app commercially, review the applicable API license/plan.
Requests send a grid point near the chosen trail, not the learner's live GPS
position. The application has no live-location permission request.

**Do not use this tool as a sole navigation system or a safety verdict.**
Geometry may be incomplete or stale. The named geometry can include disconnected
parts and side branches. NPS snapshot data here contains no elevations.
Forecasts do not establish conditions along an entire mountain route. Check
[current NPS conditions](https://www.nps.gov/acad/planyourvisit/conditions.htm)
and use appropriate outdoor judgment, equipment, and maps.

## Architecture and execution isolation

Python standard library HTTP server + SQLite; buildless HTML/CSS/JavaScript;
vendored Leaflet; Ubuntu/g++/Python runner. No runtime pip or npm install.

```text
Browser ── localhost:8765 ── web (non-root, optional AI key)
                              │
                              ├── local SQLite volume
                              ├── fixed weather / optional AI providers
                              └── bounded file queue ── runner supervisor
                                                       │
                                                       └── compiler/program
                                                           UID/GID 65534
                                                           clean environment
```

- No Docker socket is mounted into either service.
- The runner has `network_mode: none`, no journal/data volume, and no API key.
- Its supervisor drops compiler/program privileges to `nobody`.
- The shared queue is inaccessible to the learner's UID/GID.
- Both root filesystems are read-only. Execution happens in bounded ephemeral
  `/tmp`; only the runner's tmpfs permits native binary execution.
- Containers have CPU, memory, PID, and tmpfs limits, no-new-privileges, and dropped
  capabilities. The supervisor keeps only the capabilities needed for workspace
  cleanup, privilege dropping, and terminating children.
- Child processes have additional CPU, address-space, file-size, file-descriptor,
  and process-count limits. Output is bounded. Stop/timeouts clean up child
  processes even if they created a new process group.
- Source is bounded to 30 KB. No shell interpolation is used for compile/run.
- The app checks Host/Origin for localhost, requires JSON for writes, sends CSP
  and anti-embedding headers, and renders untrusted text without HTML evaluation.
- There is **no automatic host-code-execution fallback**.

This is appropriate for a personal local learning tool, **not a hardened
multi-tenant public code-execution service**. Do not expose it on the internet.
Containers reduce risk; they are not a proof against kernel/runtime exploits.

## Data, updates, and backups

The Compose volumes are `fieldwork-acadia_learning-data` and
`fieldwork-acadia_execution-queue`. The SQLite database is in the former.

Use **Field guide → Download a backup** before updates or moving computers. A
backup includes drafts, working checkpoints, reflections, journal entries, and
imported routes. It does not include the API key, downloaded map tiles, or chat
history. Restore with **Merge a backup**.

```bash
docker compose up --build -d  # rebuild after a source update, keeping data
docker compose down          # remove containers/network, keeping data volumes
```

**Do not run `docker compose down -v` unless you intend to delete learning data.**

## Developer validation

From the containing repository root:

```bash
python3 -m pytest -q acadia_trail_lab/tests
node --check acadia_trail_lab/static/app.js
bash -n "acadia_trail_lab/Start Fieldwork.command"
```

Validate every worked solution in the real restricted runner, plus isolation,
compilation failures, timeouts, cancellation, and bounded output:

```bash
cd acadia_trail_lab
docker compose build
docker compose run --rm --no-deps -T runner python3 - < tests/runner_checks.py
```

Browser coverage uses an isolated `fieldwork-acadia-e2e` Compose project on port
8766 with separate learning volumes:

```bash
# Use a development virtualenv with playwright installed, plus Chrome:
python acadia_trail_lab/e2e/browser_checks.py

# Or the local web-app-driver skill:
python /path/to/web-app-driver/scripts/web_app_driver.py run \
  --manifest acadia_trail_lab/e2e/manifest.json --scenario workshop
```

Browser artifacts go under `.workspace/browser/` and are not included in releases.

For a UI-only local development session without Docker:

```bash
python3 -m acadia_trail_lab --port 8765
```

The app loads and stores local drafts/journal entries, but correctly refuses to
run learner code until an isolated runner is available. Production use should use
Compose rather than manually sharing the execution queue.

## Source layout

```text
app.py           HTTP, fixed-provider adapters, job submission, backup handling
curriculum.py    authored lessons, starters, hints, checks, worked solutions
runner.py        source generation and restricted execution supervisor
geo.py           NPS grouping, distance math, bounded GPX import/export
store.py         SQLite persistence and checkpoint semantics
tutor.py         honest offline guide + optional consent-gated cloud tutor
static/          interface, styling, map library
scripts/         explicit source refresh and portable archive packaging
tests/           regression tests and container-only runner checks
e2e/             browser scenario/manifest and end-to-end checks
```
