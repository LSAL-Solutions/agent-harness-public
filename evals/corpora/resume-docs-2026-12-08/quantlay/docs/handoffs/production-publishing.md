# Publishing the Flutter site

The public domain is **quantlay.world**. It is served by `deployment/quantlay` in namespace `quantlay`, pinned to Spark 1. Cloudflare routes the domain to the existing `quantlay-web` service; no DNS or tunnel edits are needed for a site update.

The deployment has web, scenario and feed containers. Frontend updates replace only the web image. The current nginx configuration retains `/feed/`, `/scenario-api/`, the saved runtime files and the existing mounted user data. It serves bootstrap and version metadata without persistent caching.

## Build and verify

Freeze `lib`, `assets`, `web`, `renderer`, build scripts and dependency locks into a release directory outside the live development checkout. Record a complete source digest. Rebuild the browser renderers there, then build Flutter with the production feed:

```sh
node scripts/build_explorer.mjs
node scripts/flutter.mjs build web --release --no-web-resources-cdn --no-wasm-dry-run --dart-define=QUANTLAY_FEED_URL=https://quantlay.world/feed/ --build-number=2026092105
```

Use a new build number for each release. Test the compiled output in desktop and phone viewports, light and dark appearance. Mobile plots mount when scrolled into view. Path selection opens the shared side sheet; the full market rail expands independently of the conditional fan table.

Package only the compiled site into the web image, preserving the existing nginx and runtime configuration. Push to the existing registry and deploy by its immutable digest. Keep the previous digest for rollback. The production host must pull the candidate before the writer is stopped.

## Existing production gates

Spark 1 owns `[internal]/quantlay-production`. Its `bin/release.py` contains the established state inspection, quiescence, snapshot and compatible rollback helpers. Its production release lock must cover the rollout. The workload uses `Recreate` to keep a single state writer.

Before rollout, verify the previous manifest, current image identities, Spark 1 placement, the entire new Flutter capsule, and the state schema. Dry-run the candidate manifest. Stop the writer, take the private pre-rollout state snapshot, then apply the candidate. Never restore or migrate user state as part of a frontend update.

Run the existing production `deploy/accept.py` from the retained backend source with the new extracted Flutter capsule. It verifies every served Flutter file, the feed contract, frozen runtime hashes, all sixteen saved games, backend identity and disabled execution routes. A failure restores the previous image only after checking state compatibility.

After acceptance, record the new deployment manifest, its checksum and the web source digest in the release receipt and `last-good.json`. Update only the Flutter capsule paths/digest in the existing host-local production configuration so a later release does not restore an older frontend. Keep the backend source revision and backend image identities intact. Verify the public domain and compare its artifact hashes with the tested build.

The 21 September releases and their repeatable rollout scripts are retained under `[internal]/quantlay-releases/` locally (`package-release.py`, `deploy-web.py`, `verify-site-routes.cjs`, `verify-public.py` in `2026-09-21-memory`) and under `[internal]/quantlay-production/releases/` on Spark 1 (including the retained `flutter-20260921-a2f023ba6943` release). Private configuration and state snapshots stay on the production host.

## Certified live-bank successor writer — 23 September 2026

The accumulated-bank assessment timer now uses
`scripts.live_reservoir_successor_runtime_v1.worker` through
`50-proved-successor-registry-v1.conf`. This is a background registry change;
the current frontend image and live read API remain unchanged. Configuration:
`quantlay-world-operations/maintenance/20260923-live-refill-v1/successor-runtime/CONFIG.json`
(SHA-256 `9d1f3645f3990a9941aa828512f593dfe3b9ea676d1f254d158d95f40f36d40b`).

Every successor must preserve the complete previous path/station prefix under
the same authority. An ambiguous branch retains the already served head; a
missing head proof refuses publication. The writer uses the original worker
lock, confidence ledger, five-second timer, 1-GiB cap and no swap. Eleven focused
controls passed. A private native 8,192-to-9,216 append preserved its forecast
anchor; the public catalog remained exact after deployment (eight games,
65,536 forecast paths, 93,184 live-bank paths). Spark1 verified the new registry
hash through the existing CX7 NFS mount. No source or path-bank transfer occurred.

Automatic live refill execution is still disabled pending supervised native
execution and its release controls. The writer alone does not authorize new
simulation. Evidence and the exact previous pointer are in
`quantlay-world-operations/maintenance/20260923-live-refill-v1/successor-deployment/`.
For rollback, first stop the timer/service and confirm that no successor head
has been served. Then remove only this override, reload systemd and restart the
original timer. If a head has been served, retain its registry and investigate;
returning to the old writer would discard that extension.

## Latest verified release

Build `20260923195131` is deployed on `https://quantlay.world`:
`[internal]/quantlay/web@sha256:7ccbf305215554c0f563662bc33df0ffb19c03487031f4e7efa285ff77accce2`.
Its source digest is `55866759b003c88a1abd874cda832d9cb85e62049168d19fde6876f3f8ef4802`.
The existing production gate verified all 528 frontend files, sixteen saved
games, 52 bound members, the feed and seven disabled execution routes. The change
adds background-refill status to the existing live panel. No source file was
removed. Focused checks passed: 30 Python controls, 103 Dart/widget tests, static
analysis, four compiled desktop/phone/theme checks and three separately labeled
synthetic lifecycle checks.

The app uses `/live-readout/v4/`, with 404-only fallback through V3, V2 and V1.
V4 independently binds queued, running, validating, ready and held evidence to
the current issue, probability law and path bank. The server accepts running claims only with a worker heartbeat less than
fifteen seconds old. Displayed claims expire locally, including while a new
HTTP request is pending. The panel refreshes every ten seconds. Invalid
operational status leaves independently valid probability bounds available;
invalid state or mass evidence still refuses the probability read. Extra paths
do not establish convergence or authorize point probabilities.

Spark1 uses `60-background-refill-readout-v1.conf` and configuration
`quantlay-world-operations/maintenance/20260923-live-refill-v1/readout-runtime/CONFIG.json`
(SHA-256 `e7da36cb7244ba340b28c73a792720b4e27f2af40e3680532eaf5ba155bdcdb7`).
The reader retains a 512-MiB cap, no swap and the read-only CX7/NFS authority view.
Native and public API checks retained all eight forecast banks and their current
live populations exactly. Public source records were stale during verification;
positive lifecycle controls are explicitly synthetic.

Automatic refill execution remains disabled at this checkpoint. The readout's
`EXECUTOR_CURRENT.json` pointer is absent until the distinct supervised execution
release passes its native comparison and registration. The V2 worker now publishes
exact issue, probability-law and bank identity for queue/hold states, maintains
validation heartbeats, and recovers validation only inside the same protected
resource window. The 66 focused runtime/readout controls and identity checks
against all eight real banks passed; the unchanged supervisor retains ten
real-process controls.

The new `quantlay-refill-activation-v1.timer` is armed with a 512-MiB cap and no
swap. Its 22 isolated activation controls passed. It waits for the source-pinned
32-path native comparison in `native-execution-control-v2/PLAN.json`, which itself
waits for the existing generation and finalizer to clear. Native PASS permits
registration; the watcher then shares metadata/code over the existing CX7/NFS
view and requires the Spark1 API to recognize the exact configuration before
enabling the worker timer. No path banks are copied. The plan is
`quantlay-world-operations/maintenance/20260923-live-refill-v1/activation/PLAN.json`
(SHA-256 `c47dcbda7d708534550aeb59fc95776766194a5e279558345ffaa0477a5656c6`).
Check its `STATE.json` for subsequent activation; this checkpoint does not claim
that native parity or an actual live refill has completed. Draft, plan and Python
sources must not change while a permission or child is active.

Local release: `[internal]/quantlay-releases/2026-09-23-background-refill-readout-v1`.
Production release: `[internal]/quantlay-production/releases/flutter-20260923195131-55866759b003`.
Evidence and scope audit: `quantlay-world-operations/maintenance/20260923-live-refill-v1/READOUT_UI_RECEIPT.json`.
Rollback frontend: `web@sha256:add9487a2740eaedb8e8f4da714684bcf23204c1f1199a29c2fe3bb0ffcf9897`.
Reader rollback removes only the `60-background-refill-readout-v1.conf` override
and restarts the service; the app's earlier-version fallback is tested. This is
a readout implementation milestone. Native refill execution, remaining adaptive
games and a fresh recurring production cycle remain outstanding.

## Previous timed-live release

Build `20260923172346` was published on `https://quantlay.world`. Its immutable image is
`[internal]/quantlay/web@sha256:add9487a2740eaedb8e8f4da714684bcf23204c1f1199a29c2fe3bb0ffcf9897`
and source digest is `abdfcccbce077a30c2e923fbabe90106be5562a466ad009af5e3295e78f34ddc`.
All 528 frontend files, 21 public artifacts, eight forecast bindings and sixteen
saved games passed the existing publication gates. Four local and four public
phone/desktop/theme browser checks passed. Focused validation includes 55 Python
controls, 68 live UI tests, 24 Python receipt vectors in both Dart and compiled
JavaScript, native cold replay, and three separate synthetic browser controls.

The app now uses `/live-readout/v3/`, with 404-only fallback to `/v2/` and `/v1/`.
A pending timed compilation retains the previous exact-state response. Stale
observations withhold reads. The registered hierarchy preserves the actual period
and clock at every tier; the broader distance cell and distance kernel carry
visible approximation labels. Missing recorded clock coverage remains unknown,
including on paths with known final scores. All original weights, unresolved
mass, published forecast anchors and simulation probability-law identities remain
intact. A changed state, tier, membership or read measure requires its own
convergence assessment; no pregame certificate is inherited.

Background compilation produces small immutable joint-outcome CDFs. Requests
using those CDFs do not scan the path bank or invoke a simulator. The lean native
18,432-path diagnostic used 38 MiB peak RSS; individual tier compilation took
0.14–0.30 seconds and 10,000 line-only reads took 0.0134 seconds. These are native
diagnostic timings, not an end-to-end browser latency claim. Public observations
were stale pregame records during release verification; the positive compiled
state controls were independently labeled native and synthetic evidence.

Spark1's production reader retains its 512-MiB cap and no swap. Spark2's new
`quantlay-timed-live-read-v1.timer` runs one compilation and one prefix assessment
at most per cycle, under a 1-GiB cap, no swap and a 34-GiB physical admission guard.
It shares the original confidence-family ledger. Source and path banks remain a
single read-only CX7/NFS copy. Existing source observers, accumulated-bank
refresh, assessment endpoints, simulations and memory floors remain in place.

Automatic conditional refill execution remains unfinished. Low support explicitly
reports a requested but unstarted refill; the interface retains empirical bounds
and does not claim point probabilities or convergence from additional path count.
Remaining adaptive games and a fresh recurring production cycle are also still
outstanding. This is an implementation milestone, not full production completion.

Consolidated evidence and the requirement-by-requirement scope audit:
`[internal]/quantlay-world-operations/maintenance/20260923-live-timed-conditioning-v1/IMPLEMENTATION_RECEIPT.json`
(SHA256 `b62902ff41f402d35febe6313b781bd9cc2e3105713c41a8ca347a291993bb53`).
The frozen release and local/public browser evidence are under
`[internal]/quantlay-releases/2026-09-23-timed-live-readout-v1`.

Rollback frontend: `web@sha256:880bde90d32e008572f0889137dfbf89c75525aae08af9bbfb640f57f0e8189a`.
The reader's added drop-in is `50-timed-state-read-v1.conf`; removing only it and
restarting the reader restores the accumulated `/v2/` entry point. The new app's
legacy fallback is tested. The temporary local preview and remote shadow reader
have been stopped; the production services remain active.

## Previous accumulated-live release

Build `20260923154952` was published on `https://quantlay.world`. Its image is
`[internal]/quantlay/web@sha256:880bde90d32e008572f0889137dfbf89c75525aae08af9bbfb640f57f0e8189a`
and source digest is `84f0d53c3e8032ed5d70c817bde0b83ddfd41bed73073285031eb670a1ed557f`.
All 528 frontend files, 21 public artifacts, and four local plus four public
phone/desktop/theme browser checks passed. The eight published forecasts and
sixteen saved games remain available. Focused controls passed: 28 accumulated-bank
backend tests, 7 automatic-admission tests, and 40 live UI tests.

The `/live-readout/v2/` API retains the exact published forecast as its routing
anchor while exposing a separately identified larger live reservoir. The old
`/v1/` API remains available. Current live banks contain 93,184 original paths
across eight games; the published pregame forecasts still contain 65,536 paths.
The three proven extensions are LAC–BUF 16,384, NE–JAX 17,408, and NYJ–DET 18,432.
Their original 8,192 paths and every recorded station were compared exactly,
including source lineage, clock, geometry and prefix mass. Each full new bank
passed 64 controls in two cold processes. All unresolved world mass remains in
the larger population at its original `1/N` weight. No pregame convergence or
full-population point probability is inherited.

Spark1's reader remains capped at 512 MiB with no swap and serves the same-inode
banks over read-only CX7/NFS from `[internal]` to `[internal]`. The native probe
reproduced the checked local memberships and reads exactly at about 91 MiB peak
reader RAM. No source packet or bank was copied to Spark1. The original serving,
source-observation and assessment routes remain intact.

Spark2's `quantlay-accumulated-live-assessment-v1.timer` refreshes the active
bindings and independently reassesses the larger bank using the original shared
confidence-family ledger. Its worker has a 1-GiB cap, no swap, a 34-GiB physical
admission guard, and performs at most one prefix assessment per cycle.
`quantlay-live-append-admission-v1.timer` follows the bootstrap and current recurring
finalizer handoffs. It imports at most one complete compatible population per tick
under a 2-GiB cap, no swap and the same admission guard. Existing bindings reuse
their completed controls. A changed public anchor, incompatible authority,
unsealed population or conflicting final certificates remain explicit holds.
The single existing refresh worker publishes active registry pointers.

The consolidated deployment receipt is
`[internal]/quantlay-world-operations/maintenance/20260923-accumulated-live-reservoir-v1/IMPLEMENTATION_RECEIPT.json`.
It references the native proofs, all current public API identities, local/public
browser checks, runtime activation, automatic admission and exact image digest.
The HTTP release verifier's `worlds` field contains the most recent installation
increment; its `dart_reader.games` and verified public directory contain all eight
current worlds. Do not mistake the one incremental candidate for catalog coverage.

Rollback frontend: `web@sha256:8817cc3fa5f23f6ccf6cd06bd091e2b6c4dbd2dee611cb95d86a2c51c1076e15`.
The reader's added entry point is `40-accumulated-banks-v1.conf`; removing only that
drop-in and restarting the reader restores `30-state-assessment-v1.conf`.
Preserve the original external-target ledger when changing serving versions.

The full implementation goal remains open for broader registered live-state
cells/kernels, nonblocking conditional refill, remaining adaptive game dispositions,
and fresh recurring-generation end-to-end acceptance. Current games remain
pregame; missing or stale external observations withhold live bounds.

## Previous state-support assessment release

Build `20260923150808` was published on `https://quantlay.world`. Its image is
`[internal]/quantlay/web@sha256:8817cc3fa5f23f6ccf6cd06bd091e2b6c4dbd2dee611cb95d86a2c51c1076e15`
and source digest is `9503cae38aedc21d0bb537075f677affa4981ddd63c87f74f5f4f5fa58a9b595`.
All 528 frontend files, 21 public artifacts and four desktop/phone/theme browser
checks passed. The eight published populations and sixteen saved games remain.

The live panel now displays separate state-support assessment evidence. Spark2's
`quantlay-live-state-assessment-v1.timer` assesses existing certified banks in the
background, one registered independent prefix per cycle, with a 1-GiB cap, no swap
and a 34-GiB physical-memory admission guard. A repeated bank is not new evidence.
The registered matrix has 24 range/read cells and requires consecutive stability.
A stale observation, changed law or changed population cannot inherit a certificate.
The existing empirical bounds and unresolved mass remain intact; the matrix does
not itself authorize arbitrary market confidence intervals or point probabilities.
No external live certificate had been earned at deployment; current games are pregame.

Spark1's existing 512-MiB readout follows the same read-only CX7/NFS banks and adds
`stateConvergence` evidence to responses. No simulation imports enter the HTTP
process, and no app request starts a simulation or assessment. All eight current
public banks have completed automatic registration (65,536 saved paths); no corpus
or bank was copied to Spark1. The implementation, exact authorities, tests, public
checks and deployment receipts are recorded at
`[internal]/quantlay-world-operations/maintenance/20260923-live-state-assessment-v1/IMPLEMENTATION_RECEIPT.json`.
Rollback frontend: `web@sha256:28887eec0f7bbc43dab3e701425a3e4086a971a45c79f050b91ed682c6b5fca3`.
The reader's previous entry point remains in `20-publication-refresh-v1.conf`;
the new entry point is `30-state-assessment-v1.conf`. Removing only the latter and
restarting the reader restores the preceding serving implementation.

Larger accumulated reservoirs against an older public forecast, lawful broader
state cells/kernels, nonblocking refill and the remaining adaptive/recurring
execution acceptance remain separate work.

## Previous certified live readout release

Build `20260923131556` is live on `https://quantlay.world` (23 September 2026 UTC).
The frontend image is
`[internal]/quantlay/web@sha256:28887eec0f7bbc43dab3e701425a3e4086a971a45c79f050b91ed682c6b5fca3`.
The source digest is `fd5d4d663329747f14da0e9d4523d6779625c59b393efddcb79d06fb0be59ea5`.

Model → Forecasts now includes the certified live reservoir readout above the
existing forecasts. The eight published worlds and sixteen saved games remain
available. The new `/live-readout/` route proxies to Spark1's private CX7 endpoint
`[internal]`; existing feed, scenario, state and backend image bindings are
unchanged. Spark1 reads the certified bank over read-only NFS from Spark2; the bank
and raw corpus have not been copied to Spark1.

Acceptance verified 528 frontend files and 21 public artifact hashes. Desktop
and phone checks passed in both themes, locally and on the public domain, including
the original navigation, saved games, forecast views and the new readout controls.
Sixty-four cross-node replay checks matched exactly. Ten thousand line-only reads
took 0.01047 seconds without another conditioning pass.

The initially registered bank is Thursday ATL–GB's complete 8,192-path population,
including its partial paths and unresolved mass. Observation timing is explicitly
`LAST_OBSERVED_PRE_EVENT`. Missing or stale source observations withhold reads;
point probabilities and live state-local convergence are not claimed.

Automatic registration is now active through Spark2's
`quantlay-live-bank-refresh-v1.timer`. It imports one certified, publicly admitted
population at a time under a 2-GiB limit with no swap and a 32-GiB physical-memory
admission check. Every new bank passes cold replay before its registry and source
observer bindings activate atomically. Spark1 follows the registry over the same
read-only CX7 mounts; no frontend rebuild or bank copy is required. The first new
bank, Carolina–Cleveland, retained all 8,192 paths and passed 64 replay checks plus
public HTTP acceptance. The phone UI successfully switched between the registered
banks and changed a line with exact population hashes and no client-supplied state.
The operational receipt is
`[internal]/quantlay-world-operations/maintenance/20260923-live-bank-refresh-v1/IMPLEMENTATION_RECEIPT.json`.
Its `STATE.json` lists admitted and pending banks. The current reader admits up to
32 public games; a larger catalog holds explicitly until a new scope binding is
registered. Broader registered live conditioning, state-local convergence and
nonblocking refill remain separate work.

Release and validation evidence:
`[internal]/quantlay-world-operations/maintenance/20260923-live-readout-production-v1/RELEASE_RECEIPT.json`.
Public browser evidence:
`[internal]/quantlay-releases/2026-09-23-certified-live-readout-v1/public-browser/BROWSER_GATE.json`.
The live readout's persistent service is `quantlay-live-readout-v1.service` on
Spark1; the source observer is `quantlay-live-observer-v1.service` in Spark2's user
manager. Preserve the live route in future frontend packages.
Rollback frontend: `web@sha256:5b88bedb71232c9c1ca1fc7ffd7291aa4c88e901fdc0667e468533c539c3c0f5`.

## Previous compact layout v4c release

Build `2026092212` was published to `https://quantlay.world` on 23 September 2026 (UTC;
compact layout v4c: card headings at the collapse token's extent, the Games and Model title
bars, the boot rail). The immutable frontend image is
`[internal]/quantlay/web@sha256:56d0ba50faa3911576027c651cb1a9aedfc0b4c74be47c93be88f7b595e9c046`.
The source digest is `af6dced208d75313d5539c43b4751c7282761d4b88f497cf41924caf9ec153ca` (938 files).
Changes over 2026092211: every pinned card heading stands at the collapse token's extent
for its point in the collapse (taller at rest from the token's `headingStart`, the
instrument once pinned), only the outermost card heading pins while a nested one keeps the
flow through the same layout box, and a heading on the page ground pins on the page
background; the Games title collapses into the bar on every size and the Model page has its
own bar, unstacked labels and its way back beside the shared guide; the boot page shows the
retained simulation arriving as a rail with a climbing count beneath the wordmark. Same
gates and outcome: acceptance PASS with 500 files, 16 games, 52 bound members, nine public
artifact hashes matching, the stamped loader URL and the boot rail served at the edge, the
apply run detached on spark1 and polled, no test suite or browser capture on the build
machine.

Local evidence: `[internal]/quantlay-releases/2026-09-22-compact-v4c`.
Production receipt: `[internal]/quantlay-production/releases/flutter-20260922-af6dced208d7`.
Rollback frontend: `flutter-20260922-77cf9a35cb2d`
(`web@sha256:3f14cd8884c6e07bf21963a3bbd5e1671f3c72dfe543b2786cc15537c7b9226b`).

## Previous compact layout v4b release

Build `2026092211` was published to `https://quantlay.world` on 22 September 2026
(compact layout v4b: frame cost phase 1, one card-heading mechanism on every size, the
title bar on every size, the ring boot screen). The immutable frontend image is
`[internal]/quantlay/web@sha256:3f14cd8884c6e07bf21963a3bbd5e1671f3c72dfe543b2786cc15537c7b9226b`.
The source digest is `77cf9a35cb2d45a8ec8653639bd1e3b5640ca0e19165eb8db928b076b6dd6a24` (938 files).
Changes over 2026092209: every card seats its heading through the theme's collapse
mechanics on compact as on desktop (a compact card primitive; the shell declares the pin
inset once, the Games page its own); the page title bar and its mark run on every size and
carry the page's own title; the Game of the week hero pins beneath the bar with its rows
fading through the collapse; the updates title, the Explore Quantlay section and its cards
and the What if head row and rails pin; the boot screen is the ring with the five
silhouettes and the wordmark again, failing only on a script error or after 45 seconds;
frame-cost phase 1 (no per-tick rebuilds on the games bar, hero, shell or chrome; memoised
market and outcome readings; repaint boundaries per block and card; gated live feed) with
a frame readout compiled in behind `QUANTLAY_FRAME_READOUT` and `?perf=1`. Builds
2026092210 (web@sha256:1340f175…) and two earlier 2026092211 candidates were pushed and
never applied. Same gates and outcome: acceptance PASS with 500 files, 16 games, 52 bound
members, nine public artifact hashes matching, the stamped loader URL served at the edge,
no test suite or browser capture on the build machine.

Operational note from this release: an earlier `--apply` was interrupted mid-run after
the script's quiesce step, which left the deployment at zero replicas (quantlay.world
answered 502 for about 30 minutes) until the last-good release was restored through
`bin/release.py rollback_release`. Applies now run detached on spark1
(`nohup python3 deploy-web.py --apply > apply.log 2>&1 &`) and are polled for
`receipt.json` or `failure.json`; a dry run that fails the replicas assert means a
stranded quiesce, and the restore is the rollback above.

Local evidence: `[internal]/quantlay-releases/2026-09-22-compact-v4b`.
Production receipt: `[internal]/quantlay-production/releases/flutter-20260922-77cf9a35cb2d`.
Rollback frontend: `flutter-20260922-8f8b81547712`
(`web@sha256:de7c70648c6f305ea61698aa145da3ffb46540f928031e3234d810e0d8aadf91`).

## Previous compact layout v3g release

Build `2026092209` was published to `https://quantlay.world` on 22 September 2026
(compact layout v3g: every compact page's title collapses on scroll; scrolling cost cut).
The immutable frontend image is
`[internal]/quantlay/web@sha256:de7c70648c6f305ea61698aa145da3ffb46540f928031e3234d810e0d8aadf91`.
The source digest is `8f8b8154771226ed175e4187fe7cfecb347d9a21c085299cd3706057cc6a4283` (931 files).
Changes over 2026092207: the compact title of The week, What if, What happened and The
guild collapses into the bar beneath the chrome once the page scrolls, from one shell-level
control, as Games already did; the week page's pinned section header seats beneath it. The
compact Players heading no longer pins, since the block closes the page. Pinned headings
now move their own layer over a card instead of repainting it, take their per-frame
position and fade straight on the render object, and rebuild only at each of twelve
collapse steps. Build 2026092208 was built for the Players change and never pushed; this
build carries it. Same gates and outcome: acceptance PASS with 500 files, 16 games, 52
bound members, nine public artifact hashes matching, the stamped loader URL served at the
edge, no test suite or browser capture on the build machine.

Local evidence: `[internal]/quantlay-releases/2026-09-22-compact-v3g`.
Production receipt: `[internal]/quantlay-production/releases/flutter-20260922-8f8b81547712`.
Rollback frontend: `flutter-20260922-18157dffabb4`
(`web@sha256:18873e6f0109b7add8977db9aa4c4d7d78291cb02c7994394c9d87bc5e3bceec`).

## Previous compact layout v3e release

Build `2026092207` was published to `https://quantlay.world` on 22 September 2026
(compact layout v3e: the appearance button is a one-tap toggle in release builds).
The immutable frontend image is
`[internal]/quantlay/web@sha256:18873e6f0109b7add8977db9aa4c4d7d78291cb02c7994394c9d87bc5e3bceec`.
The source digest is `18157dffabb4b16ace950c8e84dfcae528a9210430d2a33aa01a4336a0962263` (931 files).
One change over 2026092206: in release builds the header's appearance button flips light
and dark from whatever is showing, system theme included; the popup menu with the reading
and development items remains a debug-build tool. Same gates and outcome: acceptance PASS
with 500 files, 16 games, 52 bound members, nine public artifact hashes matching, the
stamped loader URL served at the edge, no test suite or browser capture on the build
machine.

Local evidence: `[internal]/quantlay-releases/2026-09-22-compact-v3e`.
Production receipt: `[internal]/quantlay-production/releases/flutter-20260922-18157dffabb4`.
Rollback frontend: `flutter-20260922-919b6a851046`
(`web@sha256:fe73381c8499b37d113a358786f51ce36c7cdb1bfaf30f0cac9fafe275cedd7e`).

## Previous compact layout v3d release

Build `2026092206` was published to `https://quantlay.world` on 22 September 2026
(compact layout v3d: every build fetches its own code).
The immutable frontend image is
`[internal]/quantlay/web@sha256:fe73381c8499b37d113a358786f51ce36c7cdb1bfaf30f0cac9fafe275cedd7e`.
The source digest is `919b6a851046671790ccd410366e0d053220b918d50fc07c7f677bf090c7f166` (931 files).
One change over 2026092205: Cloudflare gives browsers a four-hour TTL on script files
regardless of the origin's `no-cache`, so a phone that had loaded the site kept the old
`main.dart.js` after a release (the site's own service worker only unregisters itself
and caches nothing). Packaging now stamps the build's digest into the loader's
`main.dart.js` URL in `flutter_bootstrap.js` and into the renderer script URLs in
`index.html`; nginx ignores the query, so a new build is a new fetch and a repeat visit
within a build stays cached. `explorer/forecast_worker.js`, `explorer/index.js` and
`explorer/schedule.js` are still loaded by plain URL from inside `main.dart.js` and keep
the four-hour window. Same gates and outcome: acceptance PASS with 500 files, 16 games,
52 bound members, nine public artifact hashes matching, the stamped URLs served fresh at
the edge, no test suite or browser capture on the build machine.

Local evidence: `[internal]/quantlay-releases/2026-09-22-compact-v3d`.
Production receipt: `[internal]/quantlay-production/releases/flutter-20260922-919b6a851046`.
Rollback frontend: `flutter-20260922-5dfe02e4ad5b`
(`web@sha256:49efae52666ec8b8ffb1eddd13a42bd2449572b6f50565169593a16ad309d953`).

## Previous compact layout v3c release

Build `2026092205` was published to `https://quantlay.world` on 22 September 2026
(compact layout v3c: the pinned, collapsing card headings run on compact too).
The immutable frontend image is
`[internal]/quantlay/web@sha256:49efae52666ec8b8ffb1eddd13a42bd2449572b6f50565169593a16ad309d953`.
The source digest is `5dfe02e4ad5b1a5356ae6c8fb26e484a4fca9b6dd0602a3229a8e98869dc28a2` (931 files).
One change over 2026092204: the theme's collapse mechanics now apply to card headings on
compact. A pin inset lets a page that already stacks chrome beneath the viewport, the
collapsed title and the pinned section header on the compact Games page, seat card
headings beneath both, and the compact Players heading with its team filter pins the same
way. Same gates and outcome: acceptance PASS with 500 files, 16 games, 52 bound members,
nine public artifact hashes matching, no test suite or browser capture on the build
machine.

Local evidence: `[internal]/quantlay-releases/2026-09-22-compact-v3c`.
Production receipt: `[internal]/quantlay-production/releases/flutter-20260922-5dfe02e4ad5b`.
Rollback frontend: `flutter-20260922-685a27db2a0e`
(`web@sha256:e07d34c2aae141b962fc07f22fdaf22e3b227fb1c42311b096c5e32fa5e3fdec`).

## Previous compact layout v3b release

Build `2026092204` was published to `https://quantlay.world` on 22 September 2026
(compact layout v3b: theme-driven cards, expressions, actions and pinned headings).
The immutable frontend image is
`[internal]/quantlay/web@sha256:e07d34c2aae141b962fc07f22fdaf22e3b227fb1c42311b096c5e32fa5e3fdec`.
The source digest is `685a27db2a0e916ebf2354769bbc6092d86867b37c4933454742af48d8472ea0` (931 files).
Changes over 2026092202: Market & model replaces the finding on desktop and compact; the
theme's layered card treatment, the shape-library chart backgrounds, the expression token
(counts run, a dragged threshold steps), the collapse token with every card heading pinned
beneath the viewport, action roles on the cards, the team bar centred under the navigation,
the appearance menu in the header, Saved views as a side sheet, Sign in as a modal or
sheet, one shared guide on every masthead, the footer's Game explorer link removed, and a
sideways swipe on the compact Games page that steps through the ticker. Build 2026092203
(`web@sha256:c5fb26c1…`, release `flutter-20260922-d4da4ddf55d9`) was packaged, pushed and
copied to spark1 but never applied; this build supersedes it. Same gates and outcome:
acceptance PASS with 500 files, 16 games, 52 bound members, nine public artifact hashes
matching, no test suite or browser capture on the build machine.

Local evidence: `[internal]/quantlay-releases/2026-09-22-compact-v3b`.
Production receipt: `[internal]/quantlay-production/releases/flutter-20260922-685a27db2a0e`.
Rollback frontend: `flutter-20260922-b04b82b61763`
(`web@sha256:c74c3a92347a107a9e395aa757a2494e0f89a551bdc638a42f17b7b4870dc574`).

## Previous compact layout v2b release

Build `2026092201` was published to `https://quantlay.world` on 22 September 2026
(compact layout v2: the mobile shell and its pages).
The immutable frontend image is
`[internal]/quantlay/web@sha256:266e32f227b9b97ce4d934622b1bec12c3182f94a4c0c7ece1dfc23688b54ef3`.
The source digest is `69a0707baf8812bee0d9c88f1cd6d001391da01675d43baa7834623a23d6e1a9`.
Everything in it is behind the compact breakpoint (below 768), so desktop is unchanged
by construction: the floating dock with the mini bar and five tabs, the season ticker
from the canonical nflverse schedule beside the catalog, the four-state week page with
its recap and count tiles, the Games page as figures, pages and previews with the
grouped market sheet, the shared How Quantlay works guide, and the compact scene band
carrying the desktop crests, venue and kickoff.

Production acceptance verified 500 frontend files, 16 games, 52 frozen runtime
members and seven disabled execution routes; all three containers are healthy and the
backend images and state schema 1 are unchanged. Nine public artifact hashes match the
candidate, allowing only the existing Cloudflare HTML injection. This release ran no
test suite and no browser capture on the build machine: concurrent verification had
reset it three times the night before, and the owner reviewed the work visually on the
development server instead. The release build, the image build and the rollout ran as
single processes with memory checked before each.

Freezing note: the renderer build regenerates `renderer/*.generated.css`, so the source
manifest must be computed after it, not before, or the packaging digest check fails.

Local evidence: `[internal]/quantlay-releases/2026-09-22-compact-v2`.
Production receipt: `[internal]/quantlay-production/releases/flutter-20260922-69a0707baf88`.
Rollback frontend: `flutter-20260921-a2f023ba6943`
(`web@sha256:2d4c0ab33d1df9c35f3455d7a6014e2626806749f445dd20f26d1051b8e9ab82`).

## Previous mobile-header release

Build `2026092105` was published to `https://quantlay.world` on 21 September 2026.
The immutable frontend image is
`[internal]/quantlay/web@sha256:2d4c0ab33d1df9c35f3455d7a6014e2626806749f445dd20f26d1051b8e9ab82`.
The source digest is `a2f023ba69433d32712c42193f3a83832a68853aa8bf5908b10cfa028a86b248`.
The shared scroll decoration now answers intrinsic-size queries, fixing popup
menu layout assertions and their cascading hit-test errors. The development
watcher ignores both generated stylesheets, preventing generated chat styles
from scheduling another renderer build and document refresh.

Production acceptance verified 498 frontend files, 16 games, 52 frozen runtime
members and seven disabled execution routes. All three containers are healthy;
backend images and state schema 1 are unchanged. Nine public artifact hashes
match the candidate, allowing only the existing Cloudflare HTML injection.
The first edge check saw a transient 502 after the rollout; the retry passed.
Live mobile Chromium menus and navigation pass. Live mobile WebKit also passes
the bounded header, Reduced motion and fourteen navigation changes with one
document load and no page errors.

Validation includes 21 focused native tests, clean shared-scroll analysis,
phone and desktop debug menus, the running dev server on port 5180, both mobile
Chromium and WebKit with system Reduced motion on/off, and all six primary
sections in light/dark at 390 and 1440 wide. Repeated navigation stayed in one
document and hidden game graphics were released. These are emulated browser
checks, not a physical iPhone test. The already deployed mobile heading,
bounded scene header, Reduced motion and memory fixes are preserved.

The running dev server was kept available. Dart changes hot-reload; the watcher
script change is loaded on the next `npm run dev` restart.

Local evidence: `[internal]/quantlay-releases/2026-09-21-mobile-header`.
Production receipt: `[internal]/quantlay-production/releases/flutter-20260921-a2f023ba6943`.
Rollback frontend: `flutter-20260921-961d941b8c01`
(`web@sha256:8796149e6800df167870da1c1d2bd2ef96fd13cf7c4230dcc909404c44e16ea8`).

## Previous memory release

Build `2026092104` was published to `https://quantlay.world` on 21 September 2026
(memory release: crest assets and section retention).
The immutable frontend image is
`[internal]/quantlay/web@sha256:8796149e6800df167870da1c1d2bd2ef96fd13cf7c4230dcc909404c44e16ea8`.
The source digest is `961d941b8c013d783ac9b59efbf3cccf4cbd4cefde6e356a27fbe48903626e77`.
Production acceptance verified all 498 Flutter files, all 16 saved games, the 52
frozen runtime members and seven disabled execution routes. All three containers
are healthy on Spark 1; backend images and state schema 1 are unchanged.

What changed: the four team crests that were 4096×4096 (GB-dark, LV-dark, NYJ,
NYJ-dark) are now 500×500 like the other sixty, with `assets/teams/index.json`
updated; the destination reader keeps only the current section and the one most
recently left mounted, so a tour no longer keeps every page resident. Under
iPhone 14 emulation the Games section costs about 150 MB less and the renderer
process returns to baseline when idle (`memory-probe-release.json`; probe with
`scripts/static_server.mjs` and `scripts/memory_probe.mjs`).

Route-driven browser checks passed at 1440×900 and 390×844 in light and dark
themes on the compiled build and on the public site: every section renders, no
page errors or failed requests, hidden Games branches release their graphics
and at most two sections stay mounted. Nine public artifacts match the tested
build, with only the established Cloudflare challenge appended to the HTML.
Cloudflare returns 403 to the Python-urllib user agent, so `verify-public.py`
now sends a browser user agent.

Known limitations carried over: the tactile golden tests and one contrast test
fail identically on the pre-change source (golden drift, not this release);
`motion_test` "rapid destination requests" was already failing; clicking header
navigation buttons in headless Chromium intermittently misses on both the
previous and this build, which is why the release check navigates by route.

Local evidence: `[internal]/quantlay-releases/2026-09-21-memory`.
Production receipt: `[internal]/quantlay-production/releases/flutter-20260921-961d941b8c01`.
The rollback frontend is the preceding layout release `flutter-20260921-8fb02b5955b9`
(`web@sha256:f392a7b38887ec4421d5af518f13d495700e4eac35fc669f3b743e09b84ec0b5`).
