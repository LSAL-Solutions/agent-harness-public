# Quantlay masthead — analysis of existing Quantmodel tensors

Analyzed 2026-09-17. Quantmodel already supplies the generalized inertia, restoring, damping, circulation, gyroscopic, memory, source, and acceleration objects needed for the masthead. The recommendation is to render its existing eight-dimensional dynamics. Flutter should supply the display clock and drawing, while Quantmodel remains the authority for motion.

This analysis reads the saved arrays and a bounded sample of retained mechanical events. It does not refit the model, generate paths, change research artifacts, or add a replacement physics model to the application.

The authoritative implementation is [NativeMechanics]([internal]/quantmodel/scripts/matchup_mechanics_v1/native.py). Its parents are `123_INVERSE_MECHANICS_V1`, `124_CONSERVATIVE_SPLIT_V1`, the final sign convention in `127_DISCRETE_DEL_V1`, and `155_FOOTBALL_MECHANICAL_PATH_RESIDUAL_V1`. The data root is `[internal]/quantmodel-data/experiments/foundation_play_data_seam_v0/player_inner_relational/overnight_20260829_p4m0`.

The complete combination is:

```text
F = -K xi + N xi - C v + Omega v + H w + B u + f
M0 a = F

a = P xi + Q v + R w + S u + c

h       = elapsed native seconds / 37
v_next  = v + h (a + innovation)
xi_next = xi + h v_next
w_next  = v_next - v
```

| Object | Shape | Existing meaning | Role in the masthead |
| --- | --- | --- | --- |
| `M0` | 8×8 | Symmetric positive-definite generalized inertia; a representative of the admitted family | Direction-dependent resistance to acceleration and kinetic geometry |
| `K = -M0 P_cons` | 8×8 | Positive-definite restoring tensor | Restoring force already present in the trajectory |
| `N = M0 P_circ` | 8×8 | Skew-symmetric positional circulation in this representation | Circulatory response already present in the trajectory |
| `C = -sym(M0 Q)` | 8×8 | Positive-definite velocity damping | Dissipation already present in the trajectory |
| `Omega = skew(M0 Q)` | 8×8 | Gyroscopic tensor | Directional turning with zero instantaneous gyroscopic power |
| `H = M0 R` | 8×8 | External memory/stencil force map | Retains dependence on prior motion |
| `B = M0 S` | 8×7 | Native source map | Applies the seven existing contextual controls |
| `f = M0 c` | 8-vector | Affine force | Existing constant term |
| `xi`, `v`, `w`, `a` | 8-vectors | State, velocity, memory/stencil state, acceleration | Actual motion and its visible trace |
| `u` | 7-vector | Down, distance, quarter, score difference, personnel, alignment, remaining clock / 1000 | Existing input state, taken from the same retained event |

These are generalized chart mechanics. `M0` is not an independently measured kilogram mass or a three-dimensional rotational inertia tensor. Changing the representative consistently changes its force tensors and leaves the acceleration law invariant. The useful object for this masthead is the model's state-space body, viewed through a screen projection.

The inspected arrays are float64. All eight source-array fingerprints checked against stage 155 matched. Their spectra are:

| Tensor | Minimum eigenvalue | Maximum eigenvalue | Finding |
| --- | ---: | ---: | --- |
| `M0` | 0.469344 | 56.968661 | Positive definite; condition number 121.379459 |
| `K` | 0.914100 | 116.963295 | Positive definite restoring component |
| `C` | 0.365771 | 208.346216 | Positive definite damping component |

The generalized restoring eigenvalues of `K q = lambda M0 q` range from 1.153126 to 2.989647. Generalized damping rates from `C q = lambda M0 q` range from 0.495931 to 7.369842. These describe the existing coupled system; they do not establish eight independent Flutter springs or a single damping ratio.

Several version distinctions matter:

- Stage 124's saved `Omega0` uses the earlier sign. Stage 127 explicitly supersedes it with `Omega = skew(M0 Q)`. The audited current adapter and retained forces use this corrected sign. Copying the old `Omega0` into a formula with `+Omega v` would reverse that force.
- `R` is the memory/stencil map acting on `w`. Its mixed-sign spectrum is not the damping spectrum. Damping is `C` acting on `v`.
- Stage 123's `M_star` was retracted. `M_cov` is covariance and is not a substitute for inertia. Use the `M0` representative and its consistent force decomposition.
- `P_circ` is an acceleration-space operator. Its force-space counterpart is `N = M0 P_circ`.

I checked the closed mechanics release selected by `CURRENT_RELEASE.json`, including its hash, manifest, world document, tensor authority and trace hash. The bounded replay sample was **2026 Week 1 DEN–KC**, seed **1015**, event ordinals **0–7**, all **2,048** retained paths in its first seed block. This is a named existing release, not a claim about the current Week 2 landing fixture or the newest population in every research branch.

| Check | Result |
| --- | --- |
| Retained states inspected | 16,384 |
| Stored acceleration | Exactly reproduced in the current NumPy evaluation |
| All seven stored force terms | Exactly reproduced |
| Positive native-clock steps | 10,171 |
| Saved next state, velocity and memory | Exactly reproduced, including saved innovations |
| `sum(forces) = M0 a` | Passed; maximum error was 0.003662 of the scale-aware tolerance |
| Gyroscopic power `v^T Omega v = 0` | Passed; maximum error was 0.000213 of the scale-aware tolerance |
| Damping power `-v^T C v <= 0` | Passed throughout; maximum observed power −0.514785 |
| Absorbed marks / coalesced zero-clock marks | 6,199 / 14; excluded from positive-time recurrence checks |

The full equations include forcing, circulation, history, stochastic innovations and boundary renewal. Positive `C` does not guarantee every full trajectory settles. For the unforced 24-coordinate `(xi, v, w)` event-step matrix, the measured spectral radius is 0.962988 at 5 native seconds, 2.220297 at 20 seconds and 6.462251 at 37 seconds. This is a check of the frozen discrete update at those fixed clock sizes, without boundary renewal. It supports using bounded retained sequences rather than extending the law indefinitely as an animation loop. It is not a new model validation or a predictive-quality test.

For the visual, an existing **2×8** screen projection is saved at `NB01_WORLD_CAPTURE_V1/display_projection.npy`. Use it after evaluating the complete dynamics:

```text
screen state        = A xi
screen velocity     = A v
screen acceleration = A a = A solve(M0, F)
```

Projecting `M0` to 2×2 and solving there generally loses hidden-coordinate effects. Keep the eight-dimensional calculation intact. For a kinetic outline, the true projection of `v^T M0 v <= 1` has shape matrix `A M0^-1 A^T`. Its measured semi-axes are **0.927151** and **1.124428** in projected chart-velocity units. A contour constructed with `A M0 A^T` instead describes a different restriction; it should not be called the projection of the full inertia ellipsoid. Neither contour gives physical body dimensions.

The masthead recommendation is a neutral moving mark based on these retained projected states, with an inertia contour as its geometric reference. The actual `K`, `C`, `N`, `Omega`, `H`, `B` and `f` already determine its motion. A short trail can reveal acceleration and turning. A fixed camera and a single declared playback-time scale can make the presentation calm while preserving relative event timing. Boundary renewals must remain distinct; a loop restart is playback, not an additional physical transition. Any interpolation between saved events is display interpolation, not an observed or solved sub-event path. A third display dimension would require an explicit additional projection; the saved projection inspected here is two-dimensional.

Use Flutter's [Ticker](https://api.flutter.dev/flutter/scheduler/Ticker-class.html) for playback and [CustomPainter](https://api.flutter.dev/flutter/rendering/CustomPainter-class.html) for drawing. A repaint notifier can update the mark without rebuilding the page. No additional physics engine is needed for this approach. A spring or rigid-body library would introduce a different law; it would not automatically consume these eight-dimensional, event-clock mechanics. Retain reduced-motion support and pause playback when the mark is not visible.

The existing [mechanics read service]([internal]/quantmodel/GAME_MECHANICS_READ_SERVICE_V1.md) exposes bounded `MECHANICS` reads with state, all force terms, acceleration, clock, innovation and provenance. Keep full traces on the model side and pass only the required display data to Flutter. The current service's frozen chart and world identities should accompany that projection.

The numeric record is [masthead-tensor-audit.json](masthead-tensor-audit.json). Reproduce it from the Quantlay repository with:

```sh
[internal]/quantmodel/.v-qm/bin/python scripts/analyze_masthead_tensors.py
```

The script hashes sources, verifies the tensor authority, checks the bounded saved trace and writes only the local audit JSON. The development tensor lab uses this playback approach; the public masthead displays the inertia projection as a static identity. `scripts/export_masthead.py` creates the bounded display artifact and provenance receipt; `lib/model/masthead_motion.dart` handles playback, and `lib/widgets/masthead.dart` draws the inertia glyph and provides the inspector. The shipped excerpt contains the first uninterrupted segment of fixed ordinals 0–7 (28 native intervals) from the verified DEN–KC release.
