# axis-learning.app: the public site

The landing page for Axis Learning, static, built with Astro. One action: try the live demo (`/demo/`, the real
app on made up content). The family's app lives on its own host; this site never signs anyone in.

```sh
cd site
npm ci
npm run dev       # http://localhost:4321
npm run build     # static files in dist/
npm run check     # the contrast gate: every text and outline pair, 13 palettes, light and dark
```

- **Source:** the page is the owner's design spec, `docs/Axis Learning landing page (1).html`, built here. Where the
  build departs from it, and why, is in `../.impeccable/surfaces/site-src-pages-index-astro.md`.
- **Tokens:** `src/styles/tokens.css` is the only place the look is set. `src/styles/global.css` fences Tailwind to
  those tokens: a value that isn't a token (`p-5`, `rounded-md`, `bg-blue-500`) is not generated.
- **Palettes:** `src/data/palettes.ts` holds the app's thirteen palettes as Material 3 roles, light and dark.
  `PaletteStyles.astro` writes them as CSS variables, and the page's picker changes `data-palette` and `data-theme` on
  `<html>`. A new palette is a new row in that file; `npm run check` says whether its text passes contrast.
- **The app's screens** (the week, a review, the helper's chat, the guide's parts) are drawn on the page in the page's
  palette, at the app's own size (`src/styles/screens.css`); there are no screenshots. The logo is drawn inline
  (`Mark.astro`, as the app's `PlotMarkPainter` draws it). `PROVENANCE.md` says where the font and the pictures come from.
- **Sign in:** the site never signs anyone in. "Sign in" (header and footer) goes to the app's own address
  (`src/data/site.ts`). In development and in a plain build that is `PUBLIC_APP_URL`, or lab's app,
  `https://lab.axis-learning.app/`, where the Auth0 sign-in (Apple, Google) already works. In the image it is left as `__AXIS_APP_URL__` and the server fills it in from
  `AXIS_PUBLIC_URL` as it sends each page, so one image serves lab and prod.
- **Serving:** `ci/build_web.sh` builds the site into `build/site` (and `ci/check_site.py` checks it), the image carries
  it at `/app/site`, and the study server (`backend/src/axis/api/site.py`) gives it to the host names in
  `AXIS_SITE_HOSTS`: the landing page and `/demo/`, never the API. Any other host is the app, as before.
- **Résumé visitors:** `?from=resume&return=<address>` shows a line above the page and carries the way back into the
  demo's links, for an allowed origin only. The origins are `DEMO_EMBED_ORIGINS` (docs/DEMO.md) at build time, kept as
  SHA-256s.
- **Design:** `../DESIGN.md` (the site's visual system), `../PRODUCT.md` (what may be said about the product),
  `../.impeccable/surfaces/site-src-pages-index-astro.md` (this page's direction and strategy).
- **Copy:** sentence case, no hyphens or dashes, "your child", one label for the one action ("Try the live
  demo"), nothing claimed that the demo can't show (no price, no models or AI, no child side photo reading).
