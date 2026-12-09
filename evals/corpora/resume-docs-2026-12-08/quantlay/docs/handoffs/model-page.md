# Model page — source mapping and reading contract

The footer's Model action opens `/model` within the persistent app shell. Navigation and the shared inner game bar remain mounted. The return URL records the originating section and its query; Back returns to that retained branch, including its scroll, selected game and filters. A direct Model URL falls back to Games. Browser Back/Forward and the selected room URL remain supported. The five primary navigation shapes are unselected on this secondary destination.

The reference owns the information architecture: a title and five rooms, one secondary tab rule, a 380px dossier rail with its own scroll, a three-card calibration reading, then a room register and state explanations. The site owns fonts, colours, spacing, surfaces, reduced motion and control styles. `QuantlayReaderTheme.dossierWidth`, `QInsetPanel`, `EvidenceCard`, `SectionTabs` and the existing mechanics reader are reused. The dossier becomes a disclosure below the masthead when the rail would compress the reading area.

## Source mapping

| Source in state-trace-sports | Quantlay page |
| --- | --- |
| `src/rails/modelDossiers.js` and `src/aperture/ModelDossier.jsx` | One plain-language dossier per room, pin/close/full record; no interpolated missing facts. |
| `src/panels/CalibrationInstrument.jsx` + `public/runtime/calibration.json` | Map, observed reliability and saved Wilson bounds; separation/error/spread; ML, spread, total, margin and player threshold reads. |
| `src/panels/BacktestInstrument.jsx` + `public/runtime/backtest.json` | Separate 2023 sensor-validation, 2024 development/calibration, 2025 opened holdout roles; weekly receipts and failures retained. |
| `src/panels/MethodologyPanel.jsx` | Published methodology sections, plus a short glossary before technical terms. |
| Existing Quantlay forecast and mechanical archive | Selected-game identity, full population count, actual drawing sample, and the original eight-coordinate mechanical field. |

`npm run export:model` copies the calibration/backtest files verbatim and extracts the published methodology array. `assets/model/instruments_index.json` binds each projection to a SHA-256 and its original source. These are retained documents, not a live scientific status feed. The repository validates each asset before display, loads each room independently and caches repeated visits. It never fits or changes a probability. The source viewer preserves original precision, omitted fields, limitations, and all additional receipts.

The 223-game V3 moneyline instrument has a=0.1738 and b=1.2433. Spread is V2 and intercept-only (b=0); total is V2 with 224 games. They are not silently combined with the currently selected 2026 game. The ML ECE increase is explicitly visible. The screenshot's attractive interpretation is not used as a substitute for the actual record. The backtest's 224-game raw moneyline entry stays separate from the 223-game V3 comparison.

## Communication audit

| Surface | What the reader learns | What they can do |
| --- | --- | --- |
| Title / context | Which game and saved season they are examining; historical calibration is separately labeled. | Return to the originating page without losing the research context. |
| Five tabs | Each room answers a different question; the sentence changes with the room. | Switch rooms, with the active room encoded in the URL. |
| World | One line is one saved game; the complete population supplies counts. | Inspect the source identity and compare complete counts. |
| Mechanics | The field is a projection of the saved solve, not an input control. | Switch the team and display representation; inspect its original source. |
| Map | A calibration changes probability coordinates; it does not rerun paths. | Compare the three distinct operators and their scopes. |
| Reliability | Dots are observed bucket frequencies; whiskers describe finite support. | Open the source bins and counts at original precision. |
| Change card | Spread, separation and calibration error answer different questions. | Inspect all scores, including the worse ones. |
| Margin / total distribution | The realized outcome is located inside its original distribution. | Compare percentile counts and interval coverage. |
| Player thresholds | A recorded line check does not confer a pricing claim. | Read the development scope and full threshold receipts. |
| Backtest | The season's role matters as much as its score. | Open individual weeks and retained conclusions. |
| Dossier | A plain sentence precedes the technical receipt. | Pin it, close it, or read/copy the complete original record. |

No data is invented for a missing instrument. An unavailable load leaves the surrounding page and back navigation intact and offers a local retry.
