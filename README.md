# StatsHub - Football Stats & Analysis

A modern Django 5 football statistics website powered by the SportMonks API v3 and Gemini AI assistant. Features real-time stats, advanced metrics with filterable tables, and AI-powered match analysis.

## Features

- **Home page**: Hero banner, country/league sidebar, curated top games, all upcoming fixtures
- **League page**: League standings table, advanced stat tables with 10+ categories, sortable/filterable/searchable
- **Fixture page**: Match details, side-by-side team stat panels, Head-to-Head mode, recent form visualization
- **AI Game Analyst**: Gemini-powered chat for each match with data-driven analysis
- **Admin**: Django admin for managing curated top games

### Stat Categories
Overview, Goals, Corners, Cards, Shots, Possession, Passes, Tackles, Fouls, Offsides

### Filters & Controls
- Last X matches (5/10/15/20)
- For vs Against
- Home vs Away
- Season (where applicable)
- Sort by any numeric column
- Search by team name
- Today-only toggle

## Tech Stack

- **Backend**: Django 5 + Python 3.11+
- **Frontend**: Tailwind CSS (CDN) + Alpine.js + HTMX
- **Animations**: CSS transitions + GSAP (hero)
- **API**: SportMonks Football API v3
- **AI**: Google Gemini (gemini-2.0-flash)
- **Database**: SQLite (dev), PostgreSQL (prod)
- **Cache**: Django LocMemCache (dev), Redis (prod)

## Setup

### 1. Clone and install

```bash
git clone <repo-url>
cd KushMaster
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env with your API keys
```

### Required environment variables

| Variable | Description |
|----------|-------------|
| `SPORTMONKS_API_TOKEN` | SportMonks API token (required) |
| `GEMINI_API_KEY` | Google Gemini API key (required for AI chat) |
| `DJANGO_SECRET_KEY` | Django secret key (auto-generated for dev) |
| `ALLOWED_HOSTS` | Comma-separated hosts (default: localhost,127.0.0.1) |

### Optional environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SPORTMONKS_BASE_URL` | `https://api.sportmonks.com/v3/football` | API base URL |
| `SPORTMONKS_AUTH_METHOD` | `query` | `query` (api_token param) or `header` (Authorization header) |
| `CACHE_TTL_FIXTURES` | `120` | Fixtures cache TTL (seconds) |
| `CACHE_TTL_STANDINGS` | `600` | Standings cache TTL |
| `CACHE_TTL_STATS` | `1800` | Stats cache TTL |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Gemini model name |
| `CACHE_BACKEND` | `django.core.cache.backends.locmem.LocMemCache` | Cache backend |
| `CACHE_LOCATION` | `statshub-cache` | Cache location (Redis URL for prod) |

### 3. Run migrations

```bash
python manage.py migrate
```

### 4. Create admin user (optional)

```bash
python manage.py createsuperuser
```

### 5. Run the server

```bash
python manage.py runserver
```

Visit http://localhost:8000/

## Project Structure

```
KushMaster/
├── statshub/              # Django project settings
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── core/                  # Core app (context processors)
│   └── context_processors.py
├── football/              # Main football app
│   ├── models.py          # CuratedTopGame, UserPreference
│   ├── views.py           # Home, League, Fixture views + HTMX partials
│   ├── urls.py
│   ├── admin.py
│   ├── services/
│   │   ├── sportmonks.py  # SportMonks API client
│   │   └── aggregator.py  # Stats aggregation layer
│   ├── templatetags/
│   │   └── stats_tags.py  # Custom template filters
│   └── management/
│       └── commands/
│           └── refresh_caches.py
├── ai/                    # AI assistant app
│   ├── models.py          # ChatMessage
│   ├── views.py           # Gemini chat endpoint
│   ├── urls.py
│   └── services/
│       └── gemini.py      # Gemini integration
├── templates/
│   ├── base.html          # Base layout
│   ├── football/
│   │   ├── home.html
│   │   ├── league_detail.html
│   │   └── fixture_detail.html
│   └── components/
│       ├── navbar.html
│       ├── sidebar.html
│       ├── match_card.html
│       ├── fixture_list.html
│       ├── league_stats_table.html
│       └── fixture_stats_panel.html
├── static/                # Static files
├── requirements.txt
├── .env.example
└── manage.py
```

## SportMonks API Client

The client (`football/services/sportmonks.py`) supports:

- **Both auth methods**: Query param (`api_token=...`) and Authorization header
- **Request options builder**: Fluent API for includes, selects, filters, sorting
- **Nested includes**: `participants:name,image_path;scores` syntax
- **Rate limit handling**: Detects 429, reads `rate_limit.resets_in_seconds`, auto-backoff
- **Retry policy**: Max 2 retries with exponential backoff
- **Caching**: Django cache with configurable TTLs per entity type
- **Logging**: Debug-level request logging, warning on rate limits, error on failures

## Management Commands

### Refresh caches

```bash
# Refresh all caches
python manage.py refresh_caches --all

# Refresh specific caches
python manage.py refresh_caches --fixtures
python manage.py refresh_caches --standings --league-id 8
python manage.py refresh_caches --countries
```

### Cron-friendly scheduling

```cron
*/3 * * * * cd /app && python manage.py refresh_caches --fixtures
*/15 * * * * cd /app && python manage.py refresh_caches --countries
```

## URL Routes

| URL | View | Description |
|-----|------|-------------|
| `/` | Home | Hero + top games + all upcoming |
| `/leagues/<id>/` | League | Standings + advanced stats |
| `/fixtures/<id>/` | Fixture | Match details + team panels + AI chat |
| `/htmx/fixtures/` | HTMX | Partial fixtures reload |
| `/htmx/league-stats/<id>/` | HTMX | Partial league stats table |
| `/htmx/fixture-stats/<id>/` | HTMX | Partial fixture stats |
| `/ai/fixtures/<id>/ask` | POST | Gemini AI chat endpoint |
| `/admin/` | Admin | Django admin |

## Production Deployment

1. Set `DEBUG=False`
2. Configure PostgreSQL via `DB_*` env vars
3. Configure Redis cache: `CACHE_BACKEND=django.core.cache.backends.redis.RedisCache`
4. Run `python manage.py collectstatic`
5. Use gunicorn: `gunicorn statshub.wsgi:application`
6. Set up cron for `refresh_caches` command
