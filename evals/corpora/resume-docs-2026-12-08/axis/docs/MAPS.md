# Maps (`axis.map/v1`)

Every map in a guide is drawn by the app from a small JSON file, so they all look
alike: soft colours that no two neighbours share, names written only where they
fit (and more as she zooms), the small states named off the coast, neighbouring
countries or states in grey, lakes, oceans, inset boxes and a compass. Light and
dark mode, any screen size.

The **files** are made by one tool, `tool/maps/build_maps.py`, which is what keeps
them consistent: nobody draws or hand-edits a map. The **drawing** is in the app
(`lib/ui/core/visuals/map_view.dart`).

## The maps the app ships

| id | What | Source |
|---|---|---|
| `us-states` | 50 states and DC; Canada, Mexico, the Bahamas, the Great Lakes; Alaska and Hawaii in insets; groups = the five regions | U.S. Census Bureau (us-atlas) + Natural Earth |
| `world` | Countries, Equal Earth projection; groups = continents | Natural Earth 1:50m |
| `continents` | The seven continents (Russia split at the Urals, French Guiana in South America) and the oceans | Natural Earth 1:50m |
| `counties-nc` | North Carolina's counties, the states around, the Atlantic | U.S. Census Bureau (us-atlas) |

These live in `assets/maps/` and are listed in `kMaps` (`lib/model/guide.dart`).
Adding one there means a new app release; for anything else, a guide carries its
own map (below).

## Making a map

```sh
pip install shapely numpy
python3 tool/maps/build_maps.py fetch                 # the public data, once (tool/maps/.sources/, not committed)

python3 tool/maps/build_maps.py counties VA --out data/guides/<guide>/images/va-counties.map.json
python3 tool/maps/build_maps.py geojson towns.geojson --id wake-towns --name "Wake County towns" \
    --id-field GEOID --name-field NAME --kind town --credit "Wake County GIS · CC BY 4.0" \
    --out data/guides/<guide>/images/wake-towns.map.json
python3 tool/maps/build_maps.py examples              # rebuilds the four shipped maps
```

- `counties <ST>` works for any state (Louisiana's are parishes).
- `geojson` takes any polygons (towns, school districts, a park's trails as areas)
  with an id and a name per feature. `--projection local` (the default) suits a
  county or a city; `albers-usa` and `equal-earth` match the shipped maps.
  `--context other.geojson` adds grey neighbours around it. Always give `--credit`
  with the data's source and licence.

Then look at it exactly as the app will draw it:

```sh
flutter test tool/maps/preview_test.dart --dart-define=MAP=data/guides/<guide>/images/va-counties.map.json
flutter test tool/maps/preview_test.dart --dart-define=MAP=… --dart-define=WIDTH=390   # a phone
# → build/map-previews/<id>-light.png and -dark.png
```

## Using a map a guide carries

Put the file in the guide's `images/` folder (home server) and register it as an
image. With accounts, save the guide with the image's `src` set to `null` first,
then upload the file like a picture (`POST /api/guides/<id>/images/<imageId>?name=x.map.json`,
body = the file, a grown-up's sign-in); the server fills in `src`.

```json
"images": { "va": { "src": "images/va-counties.map.json", "alt": "Map of Virginia's counties" } },
…
{ "id": "q2.a", "type": "map", "map": "va", "prompt": "Tap Fairfax County.", "key": "Fairfax" }
```

## The format

```json
{
  "schema": "axis.map/v1", "id": "us-states", "name": "United States", "kind": "state",
  "width": 1000, "height": 625.6, "scale": 10, "credit": "…",
  "groups": ["Northeast", "…"],
  "regions": [{ "id": "NC", "name": "North Carolina", "short": "NC", "group": "Southeast",
                "color": 0, "label": [843.0, 369.1], "room": [96.5, 54.4], "callout": true, "rings": [[…]] }],
  "context": [{ "name": "Canada", "label": […], "room": […], "rings": [[…]] }],
  "water":   [{ "name": "Lake Michigan", "label": […], "room": […], "over": false, "rings": [[…]] }],
  "places":  [{ "name": "Atlantic Ocean", "at": [x, y], "room": [w, h], "rank": 1 }],
  "insets":  [[x, y, w, h]],
  "compass": [x, y, size],
  "callouts": { "x": 948.7, "top": 211.3, "bottom": 625.6 }
}
```

| Field | Meaning |
|---|---|
| `width` | Always 1000; `height` follows the map's shape. Coordinates are map units, y down. |
| `rings` | Each ring as integers in tenths of a unit (`scale`): the first point, then every next point as the step from the one before. A region's rings are filled even-odd (holes work). |
| `color` | 0–4; no two neighbours share one (the tool works it out). The app turns them into its own soft palette, light or dark. |
| `label`, `room` | Where the name goes and the width and height of clear space there. The app writes the name in the biggest size that fits, then the `short` name, then (for `callout` regions) off the coast at `callouts`. |
| `kind` | What one region is (state, county, town…), for "Tap the map to pick counties". |
| `context` | Neighbours, drawn grey and named in capitals, never tappable. |
| `water` | Lakes; `over` ones lie inside a region and are drawn on top. |
| `places` | Water names; rank 2 (seas, bays) only show on a big or zoomed map. |
| `insets` | Boxes drawn around inset areas (Alaska, Hawaii). Zooming to a group ignores what's in them. |

The rules the tool keeps (and a hand-made file would break): neighbouring regions
share exactly the same border points, every region has a name, no region needs
more than five colours, and nothing is drawn outside `width` × `height`.
