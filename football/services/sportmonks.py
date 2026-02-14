"""
SportMonks Football API v3 client.

Supports:
- Both query-param and header authentication
- Request options: include, select, filters, sort/order
- Nested includes with ";" separator and field selection with ":"
- Rate limit handling (429 detection, backoff, resets_in_seconds)
- Django cache integration with configurable TTLs
- Robust logging and retry policy
"""

import hashlib
import json
import logging
import time
from typing import Any
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger("football")

# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class SportMonksError(Exception):
    """Base exception for SportMonks client errors."""

    def __init__(self, message: str, status_code: int | None = None, response_data: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.response_data = response_data or {}


class RateLimitError(SportMonksError):
    """Raised when API rate limit (429) is hit."""

    def __init__(self, resets_in: int = 60, remaining: int = 0, entity: str = ""):
        self.resets_in = resets_in
        self.remaining = remaining
        self.entity = entity
        super().__init__(
            f"Rate limit hit for {entity}. Resets in {resets_in}s. Remaining: {remaining}",
            status_code=429,
        )


# ---------------------------------------------------------------------------
# Request options builder
# ---------------------------------------------------------------------------


class RequestOptions:
    """Fluent builder for SportMonks v3 request options."""

    def __init__(self):
        self._includes: list[str] = []
        self._selects: list[str] = []
        self._filters: dict[str, str] = {}
        self._sort: str | None = None
        self._order: str | None = None
        self._page: int | None = None
        self._per_page: int | None = None
        self._extra: dict[str, str] = {}

    def include(self, *relations: str) -> "RequestOptions":
        """Add include relations. Supports nested via ';' separator.

        Examples:
            .include("participants", "scores")
            .include("participants:name,image_path;scores")
        """
        for rel in relations:
            if rel and rel not in self._includes:
                self._includes.append(rel)
        return self

    def select(self, *fields: str) -> "RequestOptions":
        """Select specific fields to minimize payload.

        Examples:
            .select("name", "id", "short_code")
        """
        for f in fields:
            if f and f not in self._selects:
                self._selects.append(f)
        return self

    def filters(self, **kwargs: str | int) -> "RequestOptions":
        """Add filter parameters.

        Examples:
            .filters(fixtureLeagues="8,564", fixtureDate="2024-01-15")
        """
        for k, v in kwargs.items():
            self._filters[k] = str(v)
        return self

    def sort_by(self, field: str, order: str = "asc") -> "RequestOptions":
        self._sort = field
        self._order = order
        return self

    def page(self, page_num: int, per_page: int = 25) -> "RequestOptions":
        self._page = page_num
        self._per_page = per_page
        return self

    def extra(self, **kwargs: str) -> "RequestOptions":
        """Add any extra query params."""
        self._extra.update(kwargs)
        return self

    def to_params(self) -> dict[str, str]:
        """Convert to query parameter dict."""
        params: dict[str, str] = {}
        if self._includes:
            params["include"] = ";".join(self._includes)
        if self._selects:
            params["select"] = ",".join(self._selects)
        if self._filters:
            # SportMonks uses filterX=value pattern
            for k, v in self._filters.items():
                params[f"filters[{k}]"] = v
        if self._sort:
            params["sortBy"] = self._sort
        if self._order:
            params["order"] = self._order
        if self._page is not None:
            params["page"] = str(self._page)
        if self._per_page is not None:
            params["per_page"] = str(self._per_page)
        params.update(self._extra)
        return params


# ---------------------------------------------------------------------------
# Main client
# ---------------------------------------------------------------------------


class SportMonksClient:
    """HTTP client for SportMonks Football API v3."""

    MAX_RETRIES = 2
    RETRY_BACKOFF_BASE = 2  # seconds

    def __init__(
        self,
        api_token: str | None = None,
        base_url: str | None = None,
        auth_method: str | None = None,
    ):
        self.api_token = api_token or settings.SPORTMONKS_API_TOKEN
        self.base_url = (base_url or settings.SPORTMONKS_BASE_URL).rstrip("/")
        self.auth_method = auth_method or getattr(settings, "SPORTMONKS_AUTH_METHOD", "query")
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "Content-Type": "application/json",
        })
        if self.auth_method == "header":
            self.session.headers["Authorization"] = self.api_token

    # ----- Cache helpers -----

    @staticmethod
    def _cache_key(url: str, params: dict) -> str:
        """Generate a deterministic cache key from URL + sorted params."""
        sorted_params = urlencode(sorted(params.items()))
        raw = f"{url}?{sorted_params}"
        return f"sm:{hashlib.md5(raw.encode()).hexdigest()}"

    @staticmethod
    def _cache_get(key: str) -> dict | None:
        return cache.get(key)

    @staticmethod
    def _cache_set(key: str, data: dict, ttl: int):
        cache.set(key, data, ttl)

    # ----- Core request -----

    def _request(
        self,
        endpoint: str,
        options: RequestOptions | None = None,
        cache_ttl: int | None = None,
        extra_params: dict | None = None,
    ) -> dict[str, Any]:
        """Make an API request with caching, auth, and retry logic.

        Args:
            endpoint: API path relative to base URL (e.g. "/countries").
            options: RequestOptions builder instance.
            cache_ttl: Cache TTL in seconds. None = no cache.
            extra_params: Additional query params dict.

        Returns:
            Parsed JSON response dict.
        """
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        params = options.to_params() if options else {}
        if extra_params:
            params.update(extra_params)

        # Auth via query param
        if self.auth_method == "query":
            params["api_token"] = self.api_token

        # Check cache
        if cache_ttl:
            ck = self._cache_key(url, params)
            cached = self._cache_get(ck)
            if cached is not None:
                logger.debug("Cache HIT: %s", ck)
                return cached

        # Retry loop
        last_error = None
        for attempt in range(self.MAX_RETRIES + 1):
            try:
                logger.debug(
                    "SportMonks request [attempt %d]: %s params=%s",
                    attempt + 1, url, {k: v for k, v in params.items() if k != "api_token"},
                )
                resp = self.session.get(url, params=params, timeout=15)

                # Rate limit handling
                if resp.status_code == 429:
                    rate_info = self._parse_rate_limit(resp)
                    wait = rate_info.get("resets_in_seconds", 5)
                    logger.warning(
                        "Rate limit 429: entity=%s remaining=%s resets_in=%s",
                        rate_info.get("requested_entity", "?"),
                        rate_info.get("remaining", "?"),
                        wait,
                    )
                    if attempt < self.MAX_RETRIES:
                        time.sleep(min(wait, 10))
                        continue
                    raise RateLimitError(
                        resets_in=wait,
                        remaining=rate_info.get("remaining", 0),
                        entity=rate_info.get("requested_entity", ""),
                    )

                if resp.status_code == 404:
                    logger.warning("SportMonks 404: %s", url)
                    return {"data": [], "message": "Not found"}

                resp.raise_for_status()

                data = resp.json()

                # Cache the result
                if cache_ttl:
                    self._cache_set(ck, data, cache_ttl)
                    logger.debug("Cache SET: %s ttl=%ds", ck, cache_ttl)

                return data

            except RateLimitError:
                raise
            except requests.exceptions.RequestException as exc:
                last_error = exc
                logger.error("Request error [attempt %d]: %s", attempt + 1, exc)
                if attempt < self.MAX_RETRIES:
                    time.sleep(self.RETRY_BACKOFF_BASE ** (attempt + 1))
                    continue

        raise SportMonksError(
            f"Failed after {self.MAX_RETRIES + 1} attempts: {last_error}",
            response_data={},
        )

    @staticmethod
    def _parse_rate_limit(resp: requests.Response) -> dict:
        """Extract rate_limit object from response JSON."""
        try:
            body = resp.json()
            rl = body.get("rate_limit", {})
            return {
                "resets_in_seconds": rl.get("resets_in_seconds", 60),
                "remaining": rl.get("remaining", 0),
                "requested_entity": rl.get("requested_entity", ""),
            }
        except Exception:
            return {"resets_in_seconds": 60, "remaining": 0, "requested_entity": ""}

    # ----- High-level endpoints -----

    def get_countries(self, options: RequestOptions | None = None) -> list[dict]:
        """Fetch all countries."""
        opts = options or RequestOptions().include("leagues").select("name", "image_path", "id")
        data = self._request("countries", opts, cache_ttl=settings.SPORTMONKS_CACHE_TTL_COUNTRIES)
        return data.get("data", [])

    def get_leagues(self, options: RequestOptions | None = None) -> list[dict]:
        """Fetch all leagues."""
        opts = options or RequestOptions().select("name", "image_path", "id", "country_id")
        data = self._request("leagues", opts, cache_ttl=settings.SPORTMONKS_CACHE_TTL_COUNTRIES)
        return data.get("data", [])

    def get_league_by_id(self, league_id: int, options: RequestOptions | None = None) -> dict:
        """Fetch a single league by ID."""
        opts = options or RequestOptions().include("country", "currentSeason")
        data = self._request(f"leagues/{league_id}", opts, cache_ttl=settings.SPORTMONKS_CACHE_TTL_STANDINGS)
        return data.get("data", {})

    def get_standings(self, season_id: int, options: RequestOptions | None = None) -> list[dict]:
        """Fetch standings for a season."""
        opts = options or RequestOptions().include(
            "participant:name,image_path,short_code,id",
            "details"
        )
        data = self._request(
            f"standings/seasons/{season_id}",
            opts,
            cache_ttl=settings.SPORTMONKS_CACHE_TTL_STANDINGS,
        )
        return data.get("data", [])

    def get_fixtures_by_date(self, date_str: str, options: RequestOptions | None = None) -> list[dict]:
        """Fetch fixtures for a specific date (YYYY-MM-DD)."""
        opts = options or RequestOptions().include(
            "participants:name,image_path,short_code,id",
            "league:name,image_path,id",
            "scores",
            "state",
        )
        data = self._request(
            f"fixtures/date/{date_str}",
            opts,
            cache_ttl=settings.SPORTMONKS_CACHE_TTL_FIXTURES,
        )
        return data.get("data", [])

    def get_fixtures_by_date_range(
        self, start: str, end: str, options: RequestOptions | None = None
    ) -> list[dict]:
        """Fetch fixtures between two dates."""
        opts = options or RequestOptions().include(
            "participants:name,image_path,short_code,id",
            "league:name,image_path,id",
            "scores",
            "state",
        )
        data = self._request(
            f"fixtures/between/{start}/{end}",
            opts,
            cache_ttl=settings.SPORTMONKS_CACHE_TTL_FIXTURES,
        )
        return data.get("data", [])

    def get_fixture_by_id(self, fixture_id: int, options: RequestOptions | None = None) -> dict:
        """Fetch a single fixture with full details."""
        opts = options or RequestOptions().include(
            "participants:name,image_path,short_code,id",
            "league:name,image_path,id,country_id",
            "scores",
            "statistics",
            "events",
            "lineups",
            "state",
            "venue",
            "referee",
        )
        data = self._request(
            f"fixtures/{fixture_id}",
            opts,
            cache_ttl=settings.SPORTMONKS_CACHE_TTL_FIXTURES,
        )
        return data.get("data", {})

    def get_fixtures_by_team(
        self, team_id: int, options: RequestOptions | None = None
    ) -> list[dict]:
        """Fetch recent fixtures for a team."""
        opts = options or RequestOptions().include(
            "participants:name,image_path,short_code,id",
            "scores",
            "statistics",
            "state",
            "league:name,id",
        )
        data = self._request(
            f"fixtures/teams/{team_id}",
            opts,
            cache_ttl=settings.SPORTMONKS_CACHE_TTL_STATS,
        )
        return data.get("data", [])

    def get_head_to_head(
        self, team1_id: int, team2_id: int, options: RequestOptions | None = None
    ) -> list[dict]:
        """Fetch head-to-head fixtures between two teams."""
        opts = options or RequestOptions().include(
            "participants:name,image_path,short_code,id",
            "scores",
            "statistics",
            "state",
        )
        data = self._request(
            f"fixtures/head-to-head/{team1_id}/{team2_id}",
            opts,
            cache_ttl=settings.SPORTMONKS_CACHE_TTL_STATS,
        )
        return data.get("data", [])

    def get_team_by_id(self, team_id: int, options: RequestOptions | None = None) -> dict:
        """Fetch team details."""
        opts = options or RequestOptions().include("country", "venue")
        data = self._request(f"teams/{team_id}", opts, cache_ttl=settings.SPORTMONKS_CACHE_TTL_STATS)
        return data.get("data", {})

    def get_season_teams(self, season_id: int, options: RequestOptions | None = None) -> list[dict]:
        """Fetch all teams in a season."""
        opts = options or RequestOptions().include("participants:name,image_path,short_code,id")
        data = self._request(
            f"teams/seasons/{season_id}",
            opts,
            cache_ttl=settings.SPORTMONKS_CACHE_TTL_STANDINGS,
        )
        return data.get("data", [])

    def get_upcoming_fixtures_by_league(
        self, league_id: int, options: RequestOptions | None = None
    ) -> list[dict]:
        """Fetch upcoming fixtures for a league (using schedules endpoint or date range)."""
        from datetime import date, timedelta

        today = date.today()
        end = today + timedelta(days=14)
        opts = options or RequestOptions().include(
            "participants:name,image_path,short_code,id",
            "league:name,image_path,id",
            "scores",
            "state",
            "venue",
        ).filters(fixtureLeagues=str(league_id))
        data = self._request(
            f"fixtures/between/{today.isoformat()}/{end.isoformat()}",
            opts,
            cache_ttl=settings.SPORTMONKS_CACHE_TTL_FIXTURES,
        )
        return data.get("data", [])

    def get_topscorers(self, season_id: int, options: RequestOptions | None = None) -> list[dict]:
        """Fetch top scorers for a season."""
        opts = options or RequestOptions().include("participant:name,image_path", "player:name,image_path")
        data = self._request(
            f"topscorers/seasons/{season_id}",
            opts,
            cache_ttl=settings.SPORTMONKS_CACHE_TTL_STANDINGS,
        )
        return data.get("data", [])

    def get_season_by_id(self, season_id: int, options: RequestOptions | None = None) -> dict:
        """Fetch a season by ID."""
        opts = options or RequestOptions()
        data = self._request(f"seasons/{season_id}", opts, cache_ttl=settings.SPORTMONKS_CACHE_TTL_STANDINGS)
        return data.get("data", {})


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_client: SportMonksClient | None = None


def get_client() -> SportMonksClient:
    """Get or create the singleton SportMonks client instance."""
    global _client
    if _client is None:
        _client = SportMonksClient()
    return _client
