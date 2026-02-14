"""Football app views – home, league, fixture, and HTMX partials."""

import logging
from datetime import date, timedelta

from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from .models import CuratedTopGame
from .services.aggregator import (
    STAT_CATEGORIES,
    aggregate_team_stats,
    build_league_stats_table,
)
from .services.sportmonks import SportMonksError, get_client

logger = logging.getLogger("football")


# ---------------------------------------------------------------------------
# Home
# ---------------------------------------------------------------------------


def home(request):
    """Home page: hero + curated top games + all upcoming fixtures."""
    client = get_client()
    today = date.today()
    tomorrow = today + timedelta(days=1)
    only_today = request.GET.get("today_only", "0") == "1"

    fixtures = []
    error_msg = ""
    try:
        if only_today:
            fixtures = client.get_fixtures_by_date(today.isoformat())
        else:
            end = today + timedelta(days=3)
            fixtures = client.get_fixtures_by_date_range(today.isoformat(), end.isoformat())
    except SportMonksError as e:
        error_msg = str(e)
        logger.error("Home fixtures error: %s", e)

    # Curated top games
    curated_ids = set(
        CuratedTopGame.objects.filter(enabled=True, starts_at__gte=timezone.now())
        .values_list("fixture_id", flat=True)
    )
    top_games = [f for f in fixtures if f.get("id") in curated_ids]
    all_games = [f for f in fixtures if f.get("id") not in curated_ids]

    # If no curated games, pick first 4 as "featured"
    if not top_games and all_games:
        top_games = all_games[:4]
        all_games = all_games[4:]

    return render(request, "football/home.html", {
        "top_games": top_games,
        "all_games": all_games,
        "today": today,
        "only_today": only_today,
        "error_msg": error_msg,
        "stat_categories": STAT_CATEGORIES,
    })


# ---------------------------------------------------------------------------
# League detail
# ---------------------------------------------------------------------------


def league_detail(request, league_id: int):
    """League page: standings table + stat category tabs."""
    client = get_client()
    error_msg = ""
    league = {}
    standings = []
    stat_category = request.GET.get("stat", "overview")
    last_x = int(request.GET.get("last_x", "10"))
    home_away = request.GET.get("home_away", "all")
    for_against = request.GET.get("for_against", "for")

    try:
        league = client.get_league_by_id(league_id)
        current_season = league.get("currentSeason") or league.get("currentseason") or {}
        season_id = current_season.get("id")
        if not season_id:
            # Try to get season from league data
            seasons = league.get("seasons", [])
            if seasons:
                season_id = seasons[-1].get("id")

        if season_id:
            standings_raw = client.get_standings(season_id)
            # Flatten standings groups
            for group in standings_raw:
                if isinstance(group, dict):
                    group_standings = group.get("standings", group.get("details", []))
                    if isinstance(group_standings, list):
                        standings.extend(group_standings)
                    elif group.get("participant"):
                        standings.append(group)
    except SportMonksError as e:
        error_msg = str(e)
        logger.error("League detail error: %s", e)

    return render(request, "football/league_detail.html", {
        "league": league,
        "standings": standings,
        "stat_category": stat_category,
        "stat_categories": STAT_CATEGORIES,
        "last_x": last_x,
        "last_x_options": [5, 10, 15, 20],
        "home_away": home_away,
        "for_against": for_against,
        "error_msg": error_msg,
        "league_id": league_id,
    })


# ---------------------------------------------------------------------------
# Fixture detail
# ---------------------------------------------------------------------------


def fixture_detail(request, fixture_id: int):
    """Game page: fixture details + team stat panels + H2H."""
    client = get_client()
    error_msg = ""
    fixture = {}
    team_stats = {}
    h2h_stats = {}
    last_x = int(request.GET.get("last_x", "10"))
    stat_category = request.GET.get("stat", "overview")
    home_away = request.GET.get("home_away", "all")
    for_against = request.GET.get("for_against", "for")
    mode = request.GET.get("mode", "teams")  # "teams" or "h2h"

    try:
        fixture = client.get_fixture_by_id(fixture_id)
        participants = fixture.get("participants", [])

        if len(participants) >= 2:
            for team in participants:
                tid = team.get("id")
                team_fixtures = client.get_fixtures_by_team(tid)
                agg = aggregate_team_stats(team_fixtures, tid, last_x, home_away, for_against)
                team_stats[tid] = {
                    "team": team,
                    "agg": agg,
                }

            # H2H
            if mode == "h2h":
                t1, t2 = participants[0]["id"], participants[1]["id"]
                h2h_fixtures = client.get_head_to_head(t1, t2)
                for team in participants:
                    tid = team.get("id")
                    h2h_agg = aggregate_team_stats(h2h_fixtures, tid, last_x, "all", for_against)
                    h2h_stats[tid] = {
                        "team": team,
                        "agg": h2h_agg,
                    }

    except SportMonksError as e:
        error_msg = str(e)
        logger.error("Fixture detail error: %s", e)

    return render(request, "football/fixture_detail.html", {
        "fixture": fixture,
        "team_stats": team_stats,
        "h2h_stats": h2h_stats,
        "stat_category": stat_category,
        "stat_categories": STAT_CATEGORIES,
        "last_x": last_x,
        "last_x_options": [5, 10, 15, 20],
        "home_away": home_away,
        "for_against": for_against,
        "mode": mode,
        "error_msg": error_msg,
        "fixture_id": fixture_id,
    })


# ---------------------------------------------------------------------------
# HTMX partials
# ---------------------------------------------------------------------------


def htmx_fixtures(request):
    """HTMX partial: reload fixtures with filters."""
    client = get_client()
    today = date.today()
    only_today = request.GET.get("today_only", "0") == "1"
    league_id = request.GET.get("league_id")

    fixtures = []
    error_msg = ""
    try:
        if league_id:
            fixtures = client.get_upcoming_fixtures_by_league(int(league_id))
        elif only_today:
            fixtures = client.get_fixtures_by_date(today.isoformat())
        else:
            end = today + timedelta(days=3)
            fixtures = client.get_fixtures_by_date_range(today.isoformat(), end.isoformat())
    except SportMonksError as e:
        error_msg = str(e)

    curated_ids = set(
        CuratedTopGame.objects.filter(enabled=True, starts_at__gte=timezone.now())
        .values_list("fixture_id", flat=True)
    )

    return render(request, "components/fixture_list.html", {
        "fixtures": [f for f in fixtures if f.get("id") not in curated_ids],
        "error_msg": error_msg,
    })


def htmx_league_stats(request, league_id: int):
    """HTMX partial: league stats table for selected category/filters."""
    stat_category = request.GET.get("stat", "overview")
    last_x = int(request.GET.get("last_x", "10"))
    home_away = request.GET.get("home_away", "all")
    for_against = request.GET.get("for_against", "for")
    search = request.GET.get("search", "").strip().lower()
    sort_by = request.GET.get("sort_by", "")
    sort_dir = request.GET.get("sort_dir", "desc")

    client = get_client()
    league = {}
    standings = []
    stats_table = []
    error_msg = ""

    try:
        league = client.get_league_by_id(league_id)
        current_season = league.get("currentSeason") or league.get("currentseason") or {}
        season_id = current_season.get("id")

        if season_id:
            standings_raw = client.get_standings(season_id)
            for group in standings_raw:
                if isinstance(group, dict):
                    group_standings = group.get("standings", group.get("details", []))
                    if isinstance(group_standings, list):
                        standings.extend(group_standings)
                    elif group.get("participant"):
                        standings.append(group)

            # Fetch fixtures per team for aggregation
            team_fixtures = {}
            for s in standings:
                p = s.get("participant", {})
                tid = p.get("id")
                if tid:
                    try:
                        team_fixtures[tid] = client.get_fixtures_by_team(tid)
                    except SportMonksError:
                        team_fixtures[tid] = []

            stats_table = build_league_stats_table(
                standings, team_fixtures, stat_category, last_x, home_away, for_against
            )

    except SportMonksError as e:
        error_msg = str(e)

    # Search filter
    if search:
        stats_table = [r for r in stats_table if search in r.get("team_name", "").lower()]

    # Sorting
    if sort_by and stats_table:
        reverse = sort_dir == "desc"
        stats_table.sort(key=lambda r: r.get(sort_by, 0), reverse=reverse)

    category_info = STAT_CATEGORIES.get(stat_category, STAT_CATEGORIES["overview"])

    return render(request, "components/league_stats_table.html", {
        "stats_table": stats_table,
        "category": category_info,
        "stat_category": stat_category,
        "error_msg": error_msg,
        "sort_by": sort_by,
        "sort_dir": sort_dir,
    })


def htmx_fixture_stats(request, fixture_id: int):
    """HTMX partial: fixture stat panels."""
    client = get_client()
    last_x = int(request.GET.get("last_x", "10"))
    stat_category = request.GET.get("stat", "overview")
    home_away = request.GET.get("home_away", "all")
    for_against = request.GET.get("for_against", "for")
    mode = request.GET.get("mode", "teams")
    error_msg = ""
    team_stats = {}
    h2h_stats = {}

    try:
        fixture = client.get_fixture_by_id(fixture_id)
        participants = fixture.get("participants", [])

        if len(participants) >= 2:
            for team in participants:
                tid = team.get("id")
                team_fixtures = client.get_fixtures_by_team(tid)
                agg = aggregate_team_stats(team_fixtures, tid, last_x, home_away, for_against)
                team_stats[tid] = {"team": team, "agg": agg}

            if mode == "h2h":
                t1, t2 = participants[0]["id"], participants[1]["id"]
                h2h_fixtures = client.get_head_to_head(t1, t2)
                for team in participants:
                    tid = team.get("id")
                    h2h_agg = aggregate_team_stats(h2h_fixtures, tid, last_x, "all", for_against)
                    h2h_stats[tid] = {"team": team, "agg": h2h_agg}

    except SportMonksError as e:
        error_msg = str(e)

    display_stats = h2h_stats if mode == "h2h" else team_stats
    category_info = STAT_CATEGORIES.get(stat_category, STAT_CATEGORIES["overview"])

    return render(request, "components/fixture_stats_panel.html", {
        "display_stats": display_stats,
        "category": category_info,
        "stat_category": stat_category,
        "mode": mode,
        "error_msg": error_msg,
    })
