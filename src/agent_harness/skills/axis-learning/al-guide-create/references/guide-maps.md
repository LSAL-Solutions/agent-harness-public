---
name: guide-maps
description: Make a map for an Axis Learning study guide to the house map standard (axis.map/v1) with tool/maps/build_maps.py — any state's counties, towns or districts from GeoJSON, or rebuild the shipped U.S./world/continents/NC maps — check it with the preview renderer, and wire it into a guide as a carried .map.json. Use when a guide needs a map the app doesn't ship, or when maps need rebuilding.
---

# Making a map for a guide

Maps are never drawn or edited by hand. One tool makes every map file, and the
app draws them all the same way (soft colours, names that fit, grey neighbours,
water, insets, compass). The standard is written up in `docs/MAPS.md`.

## Is a new map needed?

The app ships `us-states`, `world`, `continents` and `counties-nc`. Use one of
those, with `focus` to zoom (a group like `"West"` or `"Africa"`, or region ids),
whenever it covers the question. Make a new map only for a different area:
another state's counties, the towns of a county, school districts, a city's
neighbourhoods.

## Steps

1. **Get the tools and data** (once per machine):
   ```sh
   pip install shapely numpy
   python3 tool/maps/build_maps.py fetch
   ```
2. **Build it**, straight into the guide's folder:
   ```sh
   # a state's counties (any state; Louisiana gives parishes)
   python3 tool/maps/build_maps.py counties VA --out data/guides/<guide>/images/va-counties.map.json

   # anything else, from GeoJSON polygons with an id and a name per feature
   python3 tool/maps/build_maps.py geojson towns.geojson \
     --id wake-towns --name "Wake County towns" --kind town \
     --id-field GEOID --name-field NAME \
     --credit "U.S. Census Bureau TIGER/Line · public domain" \
     --out data/guides/<guide>/images/wake-towns.map.json
   ```
   Good GeoJSON sources: U.S. Census cartographic boundary files (places, school
   districts, county subdivisions; public domain), state and county GIS portals
   (check the licence and put it in `--credit`). Keep only the features the
   question needs; add `--context` with the surrounding shapes so the area has
   its neighbours.
3. **Look at it** exactly as the app draws it, on a tablet and a phone:
   ```sh
   flutter test tool/maps/preview_test.dart --dart-define=MAP=data/guides/<guide>/images/wake-towns.map.json
   flutter test tool/maps/preview_test.dart --dart-define=MAP=… --dart-define=WIDTH=390
   ```
   Check `build/map-previews/<id>-light.png` and `-dark.png`: the area fills the
   frame, names are readable, small places can still be reached (zoom or "Pick
   from a list" covers them), the credit is right.
4. **Use it in the guide**: register the file as an image and point a map part at
   that image's id.
   ```json
   "images": { "towns": { "src": "images/wake-towns.map.json", "alt": "Map of the towns in Wake County" } },
   …
   { "id": "q3.a", "type": "map", "map": "towns", "prompt": "Tap Holly Springs.", "key": "Holly Springs" }
   ```
   With accounts, save the guide with `"src": null` for that image, then upload the
   file: `POST /api/guides/<guide>/images/towns?name=wake-towns.map.json`.
5. **Preview the guide** (`study-guide` skill) to see the map in place.

## Examples

`python3 tool/maps/build_maps.py examples` rebuilds the four maps the app ships,
and is the reference for how each kind is made:

| Map | Made with | Notes |
|---|---|---|
| `us-states` | `us-states` | Census states (Albers USA) + Natural Earth neighbours and lakes; Northeast states named off the coast when they're too small |
| `world` | `world` | Natural Earth countries, Equal Earth; groups = continents |
| `continents` | `continents` | countries joined per continent; Russia split at the Urals |
| `counties-nc` | `counties NC` | Census counties with the states around and the Atlantic |

To ship a new map with the app instead (only for maps many guides will use), build
it into `assets/maps/<id>.json`, add it to `kMaps` in `lib/model/guide.dart`, and
add it to the table in `docs/GUIDE_FORMAT.md`; that needs an app release.

## Rules

- Never hand-edit a `.map.json`: rebuild it. Shared borders, colours and label
  rooms are computed together.
- Always credit the data and its licence (`--credit`); the app shows it under the map.
- One question, one area: a tight map with big regions beats a big map with tiny ones.
