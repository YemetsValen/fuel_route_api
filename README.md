# Fuel Route API

A Django REST API that, given a start and finish location in the USA,
returns:

* the driving route (as geometry you can drop straight into a map),
* the cheapest set of fuel stops along that route, respecting a 500-mile
  tank range, and
* the total fuel cost for the trip, assuming 10 miles/gallon.

Built with **Django 6.1** (Python 3.12+) + **Django REST Framework**, free/no-API-key
**OSRM** for routing and **Nominatim (OpenStreetMap)** for geocoding.

---

## Table of contents

1. [Quick start](#quick-start)
2. [API](#api)
3. [How it works](#how-it-works)
4. [Design decisions & trade-offs](#design-decisions--trade-offs)
5. [Tests](#tests)
6. [Project layout](#project-layout)
7. [Limitations / what I'd improve with more time](#limitations--what-id-improve-with-more-time)

---

## Quick start

```bash
git clone <this-repo>
cd fuel_route_api
python3 -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env                # defaults work out of the box

python manage.py migrate
```

### Load the fuel price data

The CSV supplied for this assessment lives at `routing/data/fuel_prices.csv`
(8,151 rows / ~3,900 distinct cities). Import it with:

```bash
python manage.py import_fuel_prices
```

This does two things:

1. Loads every row into the `FuelStation` table.
2. Geocodes each **distinct (city, state)** pair (not each row -- that
   collapses ~8,151 rows into ~3,900 lookups) via the free Nominatim API,
   so every station gets a `latitude`/`longitude`.

Geocoding results are cached to `routing/data/geocode_cache.json`, so:

* the import only ever needs to hit Nominatim for a given city once, ever;
* re-running `import_fuel_prices` (e.g. after tweaking the CSV) is instant
  for any city already in the cache.

Nominatim's usage policy caps free usage at 1 request/second, so a
**completely cold** run over ~3,900 unique cities takes roughly an hour.
This is a one-time, offline data-preparation step -- it does **not** run on
the request/response path of the API. If you want to explore the API
immediately without waiting:

```bash
# Loads all rows, skips geocoding (stations won't have coordinates,
# so no fuel stops will be found -- useful only for smoke-testing the
# import itself).
python manage.py import_fuel_prices --skip-geocode
```

or let the full geocoding run once in the background -- it only has to
happen a single time for the lifetime of the project.

### Run it

```bash
python manage.py runserver
```

The API is now at `http://127.0.0.1:8000/api/route-plan/`.

---

## API

### `POST /api/route-plan/`

Provide the start/finish **either** as a free-text address **or** as
explicit coordinates (coordinates skip geocoding entirely and are faster):

```jsonc
// by address (2 geocoding calls + 1 routing call)
{
  "start": "Chicago, IL",
  "finish": "Denver, CO"
}
```

```jsonc
// by coordinates (0 geocoding calls, 1 routing call -- fastest)
{
  "start_lat": 41.8781, "start_lng": -87.6298,
  "finish_lat": 39.7392, "finish_lng": -104.9903
}
```

Optional overrides (all have sensible defaults from the assignment):

| field               | default | meaning                                              |
|---------------------|---------|-------------------------------------------------------|
| `tank_range_miles`  | `500`   | max miles the vehicle can travel on a full tank       |
| `mpg`               | `10`    | fuel economy used to convert miles into gallons       |
| `corridor_miles`    | `8`     | how far off the route a station may sit and still count as "along the route" |

`GET /api/route-plan/?start=Chicago,IL&finish=Denver,CO` also works, for
quick manual testing in a browser or curl one-liner.

### Example response

```jsonc
{
  "start": { "latitude": 41.8781, "longitude": -87.6298 },
  "finish": { "latitude": 39.7392, "longitude": -104.9903 },
  "start_address": null,
  "finish_address": null,
  "total_distance_miles": 1003.42,
  "total_duration_hours": 14.87,
  "vehicle_mpg": 10.0,
  "tank_range_miles": 500.0,
  "total_gallons": 100.34,
  "total_fuel_cost_usd": 312.77,
  "fuel_stops": [
    {
      "station_id": 4211,
      "name": "TA TRAVEL CENTER",
      "address": "I-80, EXIT 284",
      "city": "Lincoln",
      "state": "NE",
      "price_per_gallon": 2.999,
      "latitude": 40.79,
      "longitude": -96.68,
      "mile_marker": 487.3,
      "gallons_purchased": 41.2,
      "cost": 123.56
    }
  ],
  "route_geometry": [[-87.6298, 41.8781], "... [lon, lat] pairs ..."]
}
```

`route_geometry` is a plain list of `[lon, lat]` pairs (GeoJSON
convention) -- hand it straight to Leaflet/Mapbox/Google Maps as a
polyline, and drop a marker at each `fuel_stops[i].latitude/longitude` to
render the map. This is a backend service, so it returns map *data*
rather than a pre-rendered image; any frontend map library can render it
in a few lines.

The line is simplified before it is returned (Douglas-Peucker, 50 m
tolerance, coordinates rounded to about 1 m). OSRM's full geometry has a
vertex every few meters (9,273 points for Chicago to Denver), and that
full line is still what station matching uses. The response only needs
what a map can show: about 600 points, so Chicago to Denver went from
214 KB to 14 KB.

### `GET /api/route-plan/map/`

Same query parameters as the `GET` above, but returns an HTML page with the route drawn on an
OpenStreetMap (Leaflet) map, a marker for every fuel stop (price, gallons, cost in the popup) and the
trip totals. Open it in a browser:

```
http://127.0.0.1:8000/api/route-plan/map/?start=New York, NY&finish=Los Angeles, CA
```

### Error responses

Invalid input, an ungeocodable address, or a route with a gap between
fuel stations wider than the tank range all return `400` with a
descriptive `{"error": "..."}` body.

---

## How it works

```
client
  │  POST /api/route-plan/  {start, finish}
  ▼
routing.views.RoutePlanView
  │
  ▼
routing.services.route_planner.plan_route()
  │
  ├─ 1. geocode start/finish  (Nominatim, 0-2 calls -- skipped if lat/lng given)
  ├─ 2. get_route(start, finish)  (OSRM, exactly 1 call) -> full polyline + distance
  ├─ 3. RouteIndex.build(polyline)  -- local, no network:
  │       projects the route to flat miles and builds a k-d tree so any
  │       point can be matched to its nearest spot on the route in O(log n)
  ├─ 4. bounding-box + corridor filter over FuelStation table -- local DB
  │       query, no network -- to get the candidate stations near the route
  ├─ 5. plan_fuel_stops()  -- local greedy optimizer, no network
  └─ 6. serialize response
```

**Only one external routing call and at most two geocoding calls happen
per request** -- the fuel-price dataset is pre-loaded and pre-geocoded
once via `import_fuel_prices`, so matching stations to the route and
picking where to stop never touches the network.

### The optimizer

This is the classic "gas station" problem: stations sit at fixed
positions along the route, each with its own price, and the driver may
buy any amount of fuel at a station they stop at. The tank holds at most
`tank_range_miles` (500) worth of driving, and it starts full (that
initial tank isn't "spent" on this trip).

The optimal greedy strategy (`routing/services/optimizer.py`):

1. From the current position, look at every station reachable with the
   fuel currently on board. Drive to the **cheapest** one.
2. At that station, look ahead up to one full tank of range. If a
   **cheaper** station exists within that range, buy just enough fuel to
   reach it. Otherwise, **fill the tank completely**, or, if the destination
   is less than a tank away, buy just enough to arrive with an empty tank.
3. Repeat until the destination is reachable without buying more fuel.

So `total_gallons` is always `(total_distance_miles - 500) / 10` for trips
longer than one tank: every gallon bought is burned on this trip, and the
optimizer only decides *where* to buy it.

This never overpays: you never fill up more than necessary at an
expensive station when a cheaper one is within reach, and you never stop
short of a full tank when the cheapest option nearby is the station
you're already standing at.

If a stretch of route has no station within `tank_range_miles`, the API
returns a `400` explaining exactly where the gap is -- there's no way to
complete that trip with this vehicle without a longer detour off the
matched corridor.

---

## Design decisions & trade-offs

* **OSRM** (`router.project-osrm.org`) was chosen for routing because
  it's completely free, needs no API key, and returns a full route
  geometry in one call. **Nominatim** was chosen for geocoding for the
  same reasons. Both are public demo instances not intended for heavy
  production traffic -- see [Limitations](#limitations--what-id-improve-with-more-time).

* **Geocode once, at import time, not at request time.** The CSV has
  8,151 rows but only ~3,900 distinct cities. Geocoding those once and
  caching to disk means the request path never has to geocode a fuel
  station -- it's pure local DB + math, which is what keeps responses
  fast and keeps external API usage to a minimum per request.

* **City-level precision for fuel stations.** The source CSV has no
  lat/lon column, only a city/state and a free-text address (e.g. `"I-80,
  EXIT 284"`). Geocoding the city center is fast, reliable, and free;
  geocoding every unique full address would multiply the number of
  Nominatim calls several-fold for limited accuracy gain, since these are
  almost always right off a highway exit near that city. See
  [Limitations](#limitations--what-id-improve-with-more-time) for how
  I'd tighten this up in production.

* **Corridor matching via a k-d tree**, not a per-request loop over every
  station against every route point. A bounding-box prefilter plus a
  k-d tree nearest-neighbour query keeps this fast even though the table
  has thousands of rows and a coast-to-coast route can have hundreds of
  polyline points.

* **Greedy, not brute-force DP**, for stop selection. The greedy rule
  above is the well-known optimal strategy for this exact problem shape
  (stations on a line, continuous purchase amounts, single tank
  capacity). It scans the candidate list once per stop instead of exploring
  a search space, which takes milliseconds even for a coast-to-coast route
  with a few thousand candidate stations.

---

## Tests

Pure-logic tests (optimizer + geometry) need no network or external
services and run in well under a second:

```bash
python manage.py test routing
```

Covers:

* `routing/tests/test_optimizer.py` -- the greedy fuel-stop algorithm:
  filling up vs. buying the minimum, skipping-to-the-cheapest-reachable
  behaviour, and the "infeasible gap" error path.
* `routing/tests/test_geo_utils.py` -- haversine distance sanity checks
  and route/nearest-point indexing.
* `routing/tests/test_api.py` -- end-to-end request/response through the
  DRF views (JSON and map), with OSRM/Nominatim mocked out so the test suite
  never makes real network calls.
* `routing/tests/test_geocoding.py` -- structured city/state lookup and the
  error path when the geocoder is down.

---

## Project layout

```
fuel_route_api/
├── manage.py
├── requirements.txt
├── .env.example
├── fuel_route_api/          # Django project settings/urls
└── routing/                 # the one app
    ├── models.py            # FuelStation
    ├── serializers.py       # DRF request/response schemas
    ├── views.py             # POST/GET /api/route-plan/
    ├── admin.py
    ├── services/
    │   ├── geocoding.py     # Nominatim client + disk cache
    │   ├── routing_client.py# OSRM client
    │   ├── geo_utils.py     # haversine, route indexing / corridor matching
    │   ├── optimizer.py     # the greedy fuel-stop algorithm
    │   └── route_planner.py # orchestrates the above for one request
    ├── management/commands/
    │   └── import_fuel_prices.py
    ├── data/
    │   ├── fuel_prices.csv
    │   └── geocode_cache.json
    └── tests/
```

---

## Limitations / what I'd improve with more time

* **Public demo APIs.** OSRM's and Nominatim's public servers are rate
  limited and not meant for production load. For real traffic I'd run a
  self-hosted OSRM instance (it's open source, Docker image available)
  with a full US OSM extract, and either self-host Nominatim or move to a
  paid geocoder with better throughput.
* **City-level station coordinates.** Good enough for interstate travel
  planning, but a station listed for "Chicago, IL" could in reality be
  several miles from the city center. Geocoding the full street address
  (or sourcing a lat/lon-enriched truck-stop dataset) would tighten the
  corridor matching. I'd also consider snapping stations to the nearest
  interstate exit rather than to raw route-polyline distance.
* **Greedy vs. globally optimal with a real road network.** The
  optimizer treats the route as a 1-D line, which is correct once you've
  committed to a specific route -- but it doesn't consider small detours
  off that exact path that might unlock a much cheaper station a mile or
  two off the highway. That's a reasonable next feature.
* **Persistence/caching of route+plan results.** Currently every request
  recomputes from scratch. Since exact (start, finish) pairs repeat often
  in practice, a short-lived cache keyed on rounded coordinates would cut
  external calls even further for popular routes.
