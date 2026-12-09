# Quantlay aperture identity

The selected wordmark follows the supplied fan-tail reference. Its Q is a ring,
a small origin and three outgoing teal strokes; the standalone mark and the app icons keep all three, with their curve (2026-09-29: the earlier one-straight-tail mark read as a magnifier). The icons are drawn on the carbon tile by `scripts/export_app_icons.py`, which `export_brand.py` runs.
The origin uses the navigation's clay accent. The deformed lattice is a separate
`quantlay-wordmark-field.svg` layer, visible only while hovering the full wordmark.
It curves outside the Q and fades around the letters; the resting logo remains
clear. Navigation carries the persistent field, which bends toward the selected
tab and temporarily leans toward the hovered tab. These are decorative expressions,
not forecast data. The earlier tensor projection remains a separate laboratory view.

The letters are drawn in the field, not on top of it. One falloff, evaluated
from the node (the Q's centre), bends both layers: the hover lattice and the
letters sag by the same amount at the same distance. Every point of every outline
sags by the falloff where it stands, so the baseline bends as one continuous
line across the word: the u deepest, the y barely, each letter sloping with the
field across it rather than stepping from its neighbour. The falloff is capped near the node (weight 0.74 inside 98 units, then
an exponential decay over 207 units, 28 units of drop at weight 1), because
pure inverse distance ruins the closest letter; the u sits on the ceiling. At
the full cut the drops run u 20.7, a 15.7, n 11.8, t 9.2, l 7.7, a 6.3, y 4.8
in the logo's units, which at the splash's 196 px is the board's table in
pixels (u about 7, y under 2). The three tails ride the same field, anchored
at the node, so the letters stay above them.
The warp is baked and never animates; the ring is the only part of the mark
that moves.

Three optical cuts, chosen by the size the lockup is drawn at
(`WordmarkCut.forWidth`): `quantlay-wordmark.svg` is the full falloff (the
splash, the resting page header; lockup 150 px tall and up),
`quantlay-wordmark-medium.svg` half (page headers and cards), and
`quantlay-wordmark-app-bar.svg` none (below 32 px tall, the board's 24 px app
bar), identical to the unwarped lettering; the site's own bars and drawer draw
the lockup at 44 to 49 px and take the half cut. Each has its matching hover
lattice (`quantlay-wordmark-field*.svg`). The browser boot page's
`web/wordmark.svg` is the full cut, drawn in its field: `web/wordmark-field.svg`
is the matching lattice, which arrives once beneath the letters on the boot page
and then holds still (reduced motion shows it at rest). In the app the lattice
remains the hover layer.

The `uantlay` outlines derive from the bundled **Newsreader** variable font
(weight 600, optical size 72, nominal size 104). The font's OFL license remains
at `assets/fonts/Newsreader-OFL.txt`. The logo is outlined so font loading and
text scaling cannot alter its geometry. Flutter maps the outlined lettering to
warm neutral, the tails to the original `primary` teal, and the core and hover
lattice to the clay accent. Both appearance modes inherit their existing theme
roles. The hover mask clears the letters and Q; the lockup keeps its 560 × 170 bounds.

`QuantlayApertureMark` removes the dot and thickens the strokes below 20 logical
pixels. Header brand slots narrower than 120 pixels show the standalone mark.
The favicon is dotless; app icons use a charcoal Q on the theme's mineral tile.

Regenerate the vector assets from the repository root:

```sh
python3 scripts/export_brand.py
node scripts/render_brand_icons.mjs
```

The exporter uses `fontTools` (the system `/usr/bin/python3` has it); the raster fallback script uses the project's
installed Playwright browser. The browser and Flutter wordmarks share the same
SVG. Icon PNGs are direct renders of the corresponding SVG, with no texture or
animation inside the mark.
