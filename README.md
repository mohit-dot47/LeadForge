# LeadForge

A modular, config-driven B2B lead generation pipeline. Discovers businesses
by industry/city, filters out irrelevant results, enriches them with
website/phone/email/social data from free and paid sources, scores them,
and exports a ready-to-use CSV — per client, with client-specific targeting
rules.

## Why this exists

Built to generate qualified B2B leads for multiple clients (currently
Aronix Web Technology and JFAM Design & Build) with fundamentally different
targeting logic — e.g. chain/franchise businesses are excluded for one
client and deliberately included for another, driven entirely by
per-client config rather than hardcoded logic.

## Architecture

```
Collect (Overpass/OSM)
    -> Filter (industry-aware keyword + chain rejection, per-client)
    -> Enrich (OSM tags -> Foursquare -> Google Places -> DuckDuckGo fallback)
    -> Export (CSV)
```

Each enrichment source is chained with fallbacks: cheapest/already-available
data is used first, paid/rate-limited sources only run when needed.

## Setup

```bash
git clone <your-repo-url>
cd LeadForge
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and fill in your own API keys:

```bash
cp .env.example .env
```

- `FOURSQUARE_API_KEY` — free, no credit card required. Sign up at
  [foursquare.com/developers](https://foursquare.com/developers).
- `GOOGLE_PLACES_API_KEY` — optional. Requires a Google Cloud billing
  account (card required), but stays within the free monthly quota for
  typical usage. Skip this and the pipeline still runs — it just falls
  back to Foursquare/DuckDuckGo instead.

## Usage

```bash
python main.py --client aronix --industry manufacturing --city Gurgaon --limit 20
```

- `--client` — which config under `clients/<name>/config.json` to use
- `--industry` — must match a key in `config/osm_tags.json`
- `--city` — any city Nominatim can geocode
- `--limit` — max leads to enrich (each one costs API calls + page fetches)

Output lands in `output/<industry>_<city>.csv`.

## Adding a new client

Create `clients/<name>/config.json`:

```json
{
    "name": "Client Name",
    "industry": ["restaurant", "healthcare"],
    "services": ["what this client sells"],
    "country": "India",
    "reject_chains": true
}
```

`reject_chains` controls whether franchise/chain businesses are filtered
out — set `false` for clients where a new outlet opening is itself the
buying signal (e.g. interior design/build firms).

## Adding a new industry

Add an entry to `config/osm_tags.json` mapping the industry name to OSM
tags. Wildcard tag values (`"*"`) are automatically restricted to
node-only queries to avoid expensive polygon lookups timing out on shared
Overpass servers.

## Known limitations (being upfront, not overselling)

- **Free-tier website/contact discovery hit rate is currently ~30-55%**,
  varying significantly by industry — hospitality/retail categories have
  much better coverage in Foursquare's index than manufacturing/industrial
  SMBs.
- OSM/Overpass is free public infrastructure with no uptime guarantee —
  occasional timeouts are expected and handled with mirror fallback and
  retries, not eliminated entirely.
- No signal in this pipeline detects "business is currently expanding/
  renovating" — for clients where that's the actual buying trigger, this
  produces a category-matched prospect list for manual qualification, not
  a ranked list of active buying signals.
- Phone/email extraction is regex + `phonenumbers`-validated, not a
  verified contact database — expect some gaps and occasional stale data
  compared to a paid provider like Apollo/Hunter.

## Requirements

See `requirements.txt`. Notably uses `phonenumbers` for real phone-number
validation (not just digit-pattern matching) to reject false positives
like decimal numbers or tracking IDs that happen to be the right length.