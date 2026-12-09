# Loading and rendering findings — 19 September 2026

**Status: stopped at the user’s request.** The request-path investigation, opt-in instrumentation and bounded material cache are implemented. The focused regression suite passed 65 tests. Final comparative benchmarking was stopped because the user asked to return to layout work. Measurements retained under `evidence/loading-performance` are exploratory and include superseded styling revisions; they are not a final performance claim for the current UI.

## Scope and actual path

The inspected development UI is the Flutter web app in `[internal]/quantlay`, not a Python dataframe endpoint. `scripts/dev.mjs` runs a debug/DDC web server on spark2 at port 5180, with `QUANTLAY_FEED_URL=http://localhost:8788/`. The browser-test server builds isolated release/profile outputs with the same feed flag and asset paths. It preserves its existing `Cache-Control: no-store` policy.

`lib/main.dart` starts the live-feed/account controllers. `lib/page.dart` requests the saved-game catalog and explorer snapshots. `ExplorerRepository` coalesces and retains immutable snapshots by digest. `HomepageRepository` reads the published homepage context. `MarketPopulationRepository` loads the full retained population when a market brief needs it. Player details read published player history. `trajectory_surface_web.dart` passes the drawing subset to the existing Three.js renderer. None of these interactions calls a model or launches a simulation.

Pandas **is not on this page's blocking path**. The found pandas conversion is `scripts/export_attack.py`: an offline, selected-column Parquet export invoked during publication. It is not called by the development server, static browser-test server, Flutter build, or these browser interactions. `scripts/feed_server.mjs` polls a source, maintains a prepared envelope, and serializes that envelope on request; its sample reports and source timestamps remain distinct from the saved forecast.

Payloads, before HTTP overhead: one DEN–KC explorer snapshot 45,920 bytes; homepage context 384,082 bytes; player-history catalog about 1.3 MB; DEN–KC full market population about 2.3 MB. Sixteen explorer snapshots total about 784 KB. The all-games homepage fetch and repeated homepage-context reads are visible in the receipt. They were not the dominant stall in this run.

## Placement checked (read-only)

- Development and these browser tests: **spark2**, ARM64, NVIDIA GB10, driver 580.126.09; Flutter 3.47.4, Dart 3.13.3, Node 22.22.2.
- Kubernetes: spark1, spark2 (control plane), spark3 were Ready. `quantlay-bf857f699-tnszs` and its tunnel were on **spark1**, not the model-runtime host.
- Web container: nginx, port 8080, request 100m CPU / 128 MiB; limit 1 CPU / 512 MiB. Image digest `2991ae34e32caf67a8990b31bd8e3271cb93588dcef6922ae923a56db2231576`.
- Scenario container: `state_guard.py exec ... scenario_service_g1.py`; request 1 CPU / 2 GiB; limit 4 CPU / 16 GiB. Image digest `177d7550ebf8bc97eb531b521345f672966301acd75dc186a957174e1ae93ce4`. Its authority mount resides on spark1. No scenario job was submitted.
- A resident Python model runtime was present on spark2 (PID 433814, `/opt/stateblock/runtime/dev_instance.py`). Initial GPU process allocation was about 33 GiB; a later sample reported 0% GPU utilization. This is an observation, **not a reservation or claim that the node is idle**.
- No cluster placement, model environment, resource limits, resident state or forecast authority was changed. Existing inference request latency was not available in this audit's telemetry. Its contention effect is **unmeasured**; no claim of improved model latency is made.

The deployed nginx/scenario image and the changing local development tree are separate revisions. Measurements here apply to the explicitly recorded local builds, not automatically to the deployed website.

## Measurement contract

Opt-in `QUANTLAY_PERF=true` adds bounded browser Performance measures around asset reads/decodes, population evaluation/distribution, player history, chart encoding/mount/update and material rasterization. Labels carry published identity/size/row metadata, never data payloads or credentials. Instrumentation is compiled away when the flag is absent. Static responses carry an `X-Request-ID` and `Server-Timing` read/handler spans. Resource URLs correlate those reads with browser events; the receipt keeps response IDs separately. No clock synchronization across processes is assumed.

`node scripts/performance_audit.mjs` drives physical clicks in Playwright at 1356×1000, DPR 1, dark theme, the same DEN–KC snapshot and the same KC-by-7+ condition. Cold runs create new browser contexts. Warm reloads retain a context but **do not imply HTTP-cache hits** because the server uses no-store. Immutable repository caches are warm during repeated interactions; OS cache is not flushed. Third-party weather and map-tile requests are blocked identically in before/after runs; forecast, market and player assets and the configured feed remain real. This isolates source availability from display latency.

The browser is headless Chromium using **ANGLE SwiftShader software rendering**, not the MacBook GPU. No CPU throttling is configured. Absolute times do not estimate MacBook performance. Comparisons use the same machine, viewport, browser backend, snapshot, flags and harness; runs are sequential, without overlapping audit builds or other audit browser runs. Ordinary services and the development watcher remain running; shared-host scheduling noise is not eliminated. Builds are identified by SHA-256 because this working tree has no HEAD commit.

A flow's duration ends after its ready predicate and two animation frames. This measures first useful display, not every optional request or necessarily the end of an entrance animation. Full-condition readiness checks 143 matches in the stable drawing sample; the market brief separately checks **2,500 / 8,192** full-population matches. Game-switch readiness is the new game heading. Cold readiness is the first rendered lead-game chart. Resource timings, nested application spans, and frame intervals are reported separately: they must not be summed into a fictitious critical-path total. `context.read` wall time can include a callback waiting behind raster work; it is not storage execution time.

## Diagnosis and change

The profile resolves the dominant `createImageBitmap` call to Flutter CanvasKit's `CkOffscreenSurface.rasterizeToImageBitmaps`. It accumulated about 21.7 seconds in the initial diagnostic profile. That is presentation/raster synchronization time, not JSON or pandas. That exploratory recording ended with a harness navigation timeout and is not used for comparable p50/p95 results.

`TactileFinish` previously reused a display list, but that still replayed blurred material passes during frame presentation. The change caches the existing painter output at its logical dimensions and actual device pixel ratio; it does not reduce brush opacity or substitute new artwork. Moving masks and content remain live. Painter invalidation compares color values instead of palette object identity.

The shared workspace's plaster renderer was revised during the audit. That design edit is preserved. The final A/B builds use the **same current renderer and source tree**, with only `QUANTLAY_CACHE_MATERIALS=false` disabling the cache in the control build. Earlier matte-renderer numbers are exploratory and are not the final comparison. The cache switch has no product UI and defaults to enabled in normal builds.

`TactileRasterCache` includes size, DPR, both colors, finish and scale in its key. It is an LRU limited to 64 entries and 64 MiB of estimated RGBA pixels, disposes evicted handles, and paints oversized surfaces directly. A cache miss rasterizes the exact existing painter, then subsequent paints draw the image. Actual engine/GPU allocation may exceed the raw RGBA estimate. Only visible surfaces of at least 4,096 logical square pixels are admitted to the raster cache. Offscreen surfaces and small navigation marks still use the original painter, avoiding eager image generation for cards the user has not reached. The lightweight render object participates in the parent scroll paint traversal so newly visible surfaces can be admitted; it is not a separate repaint boundary. No data-result caching or market/model algorithm changed.

No dataframe-engine or separate-worker experiment is justified by this trace: there is no request-time dataframe workload to accelerate. Moving it to Polars, DuckDB or cuDF would not address these already-loaded frame stalls. Retain the existing publication path and authorized runtime; evaluate a worker only if future native-preparation traces show a substantial operation, including queue, transfer and encoding cost.

## Validation

The focused regression command passes 65 tests across `tactile_raster_cache_test`, `explorer_data_test`, `market_query_test`, `player_analysis_test`, `motion_test` and `matchup_rail_test`. It covers published digests/full marginals, exact condition membership, settlement rules, stale game/population responses, player provenance, carousel selection and motion. The new tests cover equivalent palette reuse, color/finish/size/DPR/scale invalidation, LRU capacity, oversized fallback, disposal/reuse, admission when an offscreen surface scrolls into view, and pixel comparison at DPR 1 and 2 for both finishes and two strengths.

Rasterizing a translucent decoration introduces an extra 8-bit premultiplied-alpha intermediate. The visual comparison allows at most 3 channel levels at any pixel and a mean below 0.5 levels out of 255 (0.2%); painter geometry, input colors and density are unchanged. This tolerance applies only to decorative pixels. Data/count/membership tests retain exact equality.

Full analysis has no errors in the final check. It reports one existing unused import in `test/password_account_test.dart` and four unrelated style notices. A stale `MatchupFrame` specimen in `test/team_plaster_board_test.dart` was brought up to its required `mediaHeight: 104` argument so the whole tree can be analyzed. No generated golden was replaced to hide a visual failure.

## Evidence and results

The final timing table was not completed. Do not use the exploratory artifacts as current before/after acceptance results. The authoritative population remains 8,192; 512 trajectories remain a drawing subset. No probability, settlement rule, condition membership, source identifier or digest is changed by the texture cache.

References: [Flutter performance practices](https://docs.flutter.dev/perf/best-practices), [Flutter build modes](https://docs.flutter.dev/testing/build-modes), [Chrome network timing reference](https://developer.chrome.com/docs/devtools/network/reference).
