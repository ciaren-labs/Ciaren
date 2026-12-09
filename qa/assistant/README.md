# Packaged editor acceptance on PostgreSQL and MySQL

The browser exercises the installed Ciaren wheel with real metadata storage, HTTP requests, CSVs and execution engines. The inference provider and OS keychain are test doubles. The test starts a separate, unprivileged database process for each invocation. It creates its own data directory, loopback port and random authentication credentials. It never accepts a database URL or uses an existing server.

## Prerequisites

Use a Linux checkout with the example CSVs, a dedicated Python environment, Chromium, and local database server binaries. PostgreSQL needs `initdb` and `postgres` from the same installation. MySQL needs Oracle MySQL Community Server 8.4 with its character sets, error messages and runtime libraries.

Build the wheel from the checkout, including the editor, and install it in the test environment. Run the harness with that environment’s Python. An editable Ciaren install cannot verify packaging.

```sh
(cd frontend && npm ci && npm run build)
(cd backend && uv build --wheel --out-dir /tmp/ciaren-review-wheels)
uv venv /tmp/ciaren-review-env
uv pip install --python /tmp/ciaren-review-env/bin/python /tmp/ciaren-review-wheels/ciaren-*.whl asyncpg aiomysql cryptography playwright
export CIAREN_TEST_CHROMIUM=/path/to/chromium
```

## Run the browser scenarios

```sh
/tmp/ciaren-review-env/bin/python qa/assistant/database_smoke.py postgresql \
  --pg-bindir /usr/lib/postgresql/17/bin --screenshots /tmp/ciaren-postgresql-shots

/tmp/ciaren-review-env/bin/python qa/assistant/database_smoke.py mysql \
  --mysqld /usr/sbin/mysqld --screenshots /tmp/ciaren-mysql-shots
```

For unpacked distributions, supply `--pg-share`, or `--mysql-basedir` and `--mysql-messages`, with paths to the matching installation. Set `LD_LIBRARY_PATH` only if the database binaries require local shared libraries. No administrative OS privileges are needed.

The harness upgrades an empty database to Alembic revision `c9d0e1f2a3b4` with the installed CLI, seeds a pinned CSV input and a flow, then upgrades to the activity revision. It checks the storage dialect, revision, table and graph directly before starting Ciaren. Chromium executes the original flow, then creates, repairs and reverts the orders audit. It exercises stale Save and Run actions, execution admission, editing during an actual run, and concurrent confirmations. Separate connections inspect the complete audit JSON, the winning graph and the linked event IDs. Temporary server state is removed on exit. Screenshots and downloaded fixture CSVs remain in the requested output directory.

For the source-checkout SQLite regression, run `python qa/assistant/editor_smoke.py --screenshots /tmp/ciaren-sqlite-shots` with Playwright installed, a built `frontend/dist`, and the backend environment at `backend/.venv`.

### Verify guided alternatives and saved Activity

With `frontend/dist` built, run this focused walkthrough using Python with Playwright and an installed Chromium. If the backend dependencies are in a different environment, pass that environment's Python with `--backend-python`.

```powershell
python qa/assistant/guided_alternatives_walkthrough.py --backend-python backend/.venv/Scripts/python.exe
```

On Windows, use the repository's owner-scoped process launcher when it is available. The walkthrough uses a temporary SQLite database and simulates OpenCode at the HTTP transport. It checks that generating and selecting two proposals leaves the saved flow unchanged, applies the earlier option by keyboard, and compares the runtime download and standalone pandas CSV. It then saves a row-limit edit. After reloading Activity, it checks the before and after values, expands the saved creation steps and previews, cancels and confirms the reversals at mobile width. It verifies the linked history and restored graph and checks for browser console errors.

Pass `--screenshots <directory>` to save the proposal comparison and expanded Activity from a passing run.

## Run the paid DeepSeek smoke locally

Use the wheel built from this branch. The script opens Chromium against a new, token-protected loopback server with its own empty database. It uses `ciaren serve` and the native DeepSeek adapter with `deepseek-flash`. In paid mode, each invocation can spend up to four API calls on synthetic examples. It makes no automatic retries. Running it again starts a new budget.

On Windows, run the following in PowerShell from the repository root. These setup commands contain no credentials.

```powershell
Push-Location frontend
npm ci --engine-strict
npm run build
Pop-Location
$qa = Join-Path $env:TEMP ("ciaren-qa-" + [guid]::NewGuid())
uv venv --python 3.12 "$qa/env"
uv build backend --wheel --out-dir "$qa/wheels"
$python = "$qa/env/Scripts/python.exe"
$wheel = (Get-ChildItem "$qa/wheels/ciaren-*.whl").FullName
uv pip install --python $python $wheel playwright pillow
& $python -m playwright install chromium
```

Have the local credential manager inject the **direct DeepSeek API key** into the process variable `CIAREN_ASSISTANT_DEEPSEEK_API_KEY` for the following command. Keep the value off the command line and out of shell history, configuration files, screen recordings and build jobs. This smoke does not import OpenCode credentials. An OpenCode Go key requires an OpenCode adapter that supports the desired DeepSeek model. Ciaren's current OpenCode allowlist does not include one.

```powershell
& $python qa/assistant/provider_walkthrough.py --paid-deepseek
```

The run asks the packaged editor to build a two-input flow, cite the Join guide, decline a scheduling request and repair a missing order. It checks the saved graph, activity, runs and schedules before and after each proposal. A separate manual sort edit invalidates a reversal preview. A fresh confirmation must restore only the Join setting. Assertions use the typed graph, citation URL and server state. A wrong proposal, refusal on a supported task or invalid response fails the smoke. On a rejected turn it checks the saved state and prints a fixed code. `JOIN_PLAN_SCHEMA` means the proposed fields failed validation, while `JOIN_REFERENCE_MISMATCH` means a correctly shaped reference pointed outside the current turn. `PROVIDER_OUTPUT_INVALID` covers malformed, empty or incomplete output. `UPSTREAM_HTTP_429` identifies an upstream rate limit; `LOCAL_TURN_BUDGET` identifies the application limit. Unknown diagnostics print `UNCLASSIFIED`. An earlier wheel can report `PROVIDER_TRANSPORT_OR_OUTPUT` because it groups transport and parsing errors. The report prints the mode, provider, model and check outcomes. The paid path produces no screenshots, GIF, request traces or response dumps.

The smoke prints a fixed stage name before each check. A `FAIL` line identifies the first failed acceptance stage. Separate `CLEANUP` lines identify teardown failures. Either produces a nonzero exit. On Windows the server starts in its own process group and teardown waits for it before retrying transient file locks. A cleanup failure after the checks does not establish a provider failure. Use the simulated recording to investigate teardown without spending another API call.

### Verify two joins and a real regression model

Use a wheel built from the same checkout as `examples/shipping-regression`. Both modes automate the packaged editor, use three synthetic CSVs, verify the provider and model, check that a proposal leaves graph, activity and runs unchanged, approve explicitly, and submit a separate Run. They check ten nodes, ten edges, the model wire and held-out test branch, the saved MLflow model and the downloaded MAE and R². The smoke uses an isolated local MLflow store. An invalid or insufficient provider reply fails acceptance.

To record with **simulated inference**, install FFmpeg on PATH as well as the browser and Python dependencies above. The recorder samples Chromium's real paint events on a 16 fps timeline, shows the pointer and compresses idle waits during training. The model training and evaluation use the real engine.

```powershell
& $python qa/assistant/provider_walkthrough.py --regression-gif docs/public/screenshots/flow-assistant-regression.gif
```

For the **paid direct DeepSeek** check on Windows, let the local credential manager inject `CIAREN_ASSISTANT_DEEPSEEK_API_KEY` into the process as described above. This mode uses at most one call to `deepseek-flash`, makes no retries and records no video or screenshots. FFmpeg is only required for recording. The live acceptance fails if the provider abstains or chooses the wrong predictors.

```powershell
& $python qa/assistant/provider_walkthrough.py --paid-deepseek-regression
```

### Record the first CSV tutorial without an account

The simulated build recording uses the packaged editor. It uploads four synthetic amounts, requests a four-node flow, confirms it and checks the downloaded CSV contains three distinct values. It also checks local validation, a guide citation and the persisted reversal after the last frame.

```powershell
& $python qa/assistant/provider_walkthrough.py --build-gif docs/public/screenshots/flow-assistant-build.gif
```

### Reproduce the Join repair recording without an account

Use the same test environment as above. The following command uses a simulated provider, the packaged editor and the same synthetic CSVs and assertions. It records selected moments from Chromium starting at the repair request and ending at the confirmed reversal. The output omits browser chrome and credential settings.

```powershell
& $python qa/assistant/provider_walkthrough.py --demo-gif docs/public/screenshots/flow-assistant-join.gif
```

### Record the showcase video

The showcase uses synthetic orders and customers CSVs. It types one request for the whole flow (join, filters, aggregate, sort, chart and CSV), reviews the proposal and its flow map in the chat, applies it and runs it to a chart. Next, a new orders export renames a column, and the run fails. Diagnose names the failing node and the missing column; its "Use order_status" button writes a fix scoped to that node, the proposal changes only that filter, and the run passes again. Each scene checks the proposal, the saved state and the downloaded output. A scene whose reply abstains, asks for a choice, hits the step limit or fails its check is retried up to twice with a more explicit request; the recording keeps only the last attempt.

A take records raw frames only: `frames/` holds the screenshots, their timestamps and a journal of scene marks, captions, pointer moves, provider waits and the on-screen rects of the elements the edit highlights. FFmpeg must be on PATH for the next two steps.

Use the **simulated** mode to adjust selectors and timing at no cost. It scripts DeepSeek's tool calls in `fixture_server.py`. In simulated mode, a failed check also writes the page text to `failure.txt`.

```powershell
& $python qa/assistant/provider_walkthrough.py --showcase-video "$env:TEMP/showcase-sim"
```

The **paid** take uses direct DeepSeek and writes no request or response dumps. It stops before any turn that could take its provider calls past `--max-provider-calls`, 100 by default, counting the server's limit of 14 calls per turn. A take without retries uses about 15 calls. Let the local credential manager inject `CIAREN_ASSISTANT_DEEPSEEK_API_KEY` into this process, as for the paid smoke above. The video shows no Connections or settings screen.

```powershell
& $python qa/assistant/provider_walkthrough.py --paid-showcase-video "$env:TEMP/showcase" --max-provider-calls 100
```

Keep the unedited take before you edit it. `archive` writes a CRF 12 4:4:4 master at 30 fps with one video frame per captured frame, the journal with the original timestamps, the rects and the scene marks; it keeps no PNG frames and refuses a folder that is not empty. `edit` decodes the frames from that master and renders the annotated cut without provider calls. It opens on the product: the poster frame under a headline, then, outside the story cuts, a time-lapse up to it. It can add a chapter progress bar and wipes, word-by-word captions, highlights and zooms, click ripples, the sent request as an inset, new nodes highlighted in order, usage figures counting up, and an outro over the product. Every position comes from the journaled rects, clicks and events; a take recorded before node and usage journaling simply lacks those two. It writes `showcase-full.mp4`, the landing `showcase.mp4` and `showcase.webm`, the README `showcase.gif`, `showcase-poster.jpg`, sample frames, `edit-params.json` and a copy of the edit scripts to a new folder. It then prints the annotation state at sample times and fails when a highlight leaves the frame or its element, or when the landing MP4 passes 4 MB, the WebM 3 MB or the GIF 6 MB. Pass a font file such as Inter, or set `CIAREN_SHOWCASE_FONT`; otherwise it uses Segoe UI. Both cuts keep the recorded pace, hold each caption for at least 1.5 s plus 0.3 s a word and show one effect at a time. `--cut build` renders Ask, Review, Apply and Run it, with the README GIF. `--cut diagnose` renders The run fails, Diagnose, Fix and Run passes with its own headline and poster and no GIF. Either cut works on any take with the same scene marks. `--cut story` renders the same build story from an earlier take's "Describe the flow" and "Review before you apply" scenes.

```powershell
& $python qa/assistant/showcase_edit.py archive "$env:TEMP/showcase" "<keep folder>/raw"
& $python qa/assistant/showcase_edit.py edit "<keep folder>/raw" "<keep folder>/edited/v2/build" "<path to Inter.ttf>" --cut build
& $python qa/assistant/showcase_edit.py edit "<keep folder>/raw" "<keep folder>/edited/v2/diagnose" "<path to Inter.ttf>" --cut diagnose
& $python qa/assistant/test_showcase_edit.py
```

On Linux, substitute the test environment's `bin/python` for `$python`. The database bootstrap regression runs with that environment using `python qa/assistant/test_database_bootstrap.py`.
