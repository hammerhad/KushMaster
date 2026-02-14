"""
Stats aggregator layer.

Accepts fixture lists and produces per-team metrics:
averages, totals, for/against splits, home/away splits, etc.
"""

import logging
from collections import defaultdict
from typing import Any

logger = logging.getLogger("football")

# ---------------------------------------------------------------------------
# Stat categories mapping (SportMonks type_id -> label)
# These IDs align with SportMonks v3 statistic type IDs.
# ---------------------------------------------------------------------------

STAT_TYPE_MAP = {
    # Corners
    34: "corners",
    # Cards
    56: "yellowcards",
    57: "redcards",
    # Goals
    52: "goals",
    # Shots
    42: "shots_total",
    44: "shots_on_target",
    45: "shots_off_target",
    58: "shots_blocked",
    # Fouls
    36: "fouls",
    # Offsides
    37: "offsides",
    # Possession
    45: "possession",
    # Throw-ins
    # (varies by plan; fallback gracefully)
    # Passes
    80: "passes_total",
    81: "passes_accurate",
    # Tackles
    78: "tackles",
    # Duels
    # Saves
    57: "saves",
}

# Friendly stat category definitions for UI
STAT_CATEGORIES = {
    "overview": {
        "label": "Overview",
        "fields": ["goals", "corners", "yellowcards", "redcards", "fouls", "offsides"],
    },
    "goals": {
        "label": "Goals",
        "fields": ["goals"],
    },
    "corners": {
        "label": "Corners",
        "fields": ["corners"],
    },
    "cards": {
        "label": "Cards",
        "fields": ["yellowcards", "redcards"],
    },
    "shots": {
        "label": "Shots",
        "fields": ["shots_total", "shots_on_target", "shots_off_target", "shots_blocked"],
    },
    "possession": {
        "label": "Possession",
        "fields": ["possession"],
    },
    "passes": {
        "label": "Passes",
        "fields": ["passes_total", "passes_accurate"],
    },
    "tackles": {
        "label": "Tackles",
        "fields": ["tackles"],
    },
    "fouls": {
        "label": "Fouls",
        "fields": ["fouls"],
    },
    "offsides": {
        "label": "Offsides",
        "fields": ["offsides"],
    },
}


def _extract_stat_value(stat: dict) -> float:
    """Pull numeric value from a stat dict, handling SportMonks nested data."""
    data = stat.get("data", stat)
    if isinstance(data, dict):
        val = data.get("value", data.get("total", 0))
    else:
        val = data
    try:
        return float(val) if val is not None else 0.0
    except (ValueError, TypeError):
        return 0.0


def extract_fixture_stats(fixture: dict, team_id: int) -> dict[str, float]:
    """Extract all stat values for a given team from a fixture's statistics.

    Returns dict like {"corners": 5, "yellowcards": 2, ...}
    """
    stats: dict[str, float] = defaultdict(float)

    statistics = fixture.get("statistics", [])
    if not statistics:
        return dict(stats)

    for stat_group in statistics:
        # SportMonks can nest stats in different ways
        if isinstance(stat_group, dict):
            participant_id = stat_group.get("participant_id") or stat_group.get("team_id")
            if participant_id and int(participant_id) != int(team_id):
                continue

            type_id = stat_group.get("type_id", 0)
            stat_name = STAT_TYPE_MAP.get(type_id)
            if stat_name:
                stats[stat_name] = _extract_stat_value(stat_group)
            else:
                # Also try to map by location/name
                location = stat_group.get("location", "")
                stat_data = stat_group.get("data", {})
                if isinstance(stat_data, dict):
                    for key, val in stat_data.items():
                        normalized_key = key.lower().replace(" ", "_").replace("-", "_")
                        try:
                            stats[normalized_key] = float(val) if val is not None else 0.0
                        except (ValueError, TypeError):
                            pass

    return dict(stats)


def extract_scores(fixture: dict, team_id: int) -> dict[str, int]:
    """Extract goals for/against from scores."""
    scores = fixture.get("scores", [])
    participants = fixture.get("participants", [])

    goals_for = 0
    goals_against = 0

    if isinstance(scores, list):
        for score in scores:
            desc = score.get("description", "")
            if desc not in ("CURRENT", "2ND_HALF", ""):
                continue
            score_info = score.get("score", {})
            p_id = score.get("participant_id", score.get("team_id"))
            if p_id and int(p_id) == int(team_id):
                goals_for = int(score_info.get("goals", 0))
            elif p_id:
                goals_against = int(score_info.get("goals", 0))

    return {"goals_for": goals_for, "goals_against": goals_against}


def is_home_team(fixture: dict, team_id: int) -> bool:
    """Determine if team_id was the home team in a fixture."""
    participants = fixture.get("participants", [])
    for p in participants:
        if int(p.get("id", 0)) == int(team_id):
            meta = p.get("meta", {})
            return meta.get("location", "").lower() == "home"
    return False


def get_result(fixture: dict, team_id: int) -> str:
    """Get W/D/L result for a team in a fixture."""
    score_data = extract_scores(fixture, team_id)
    gf = score_data["goals_for"]
    ga = score_data["goals_against"]
    if gf > ga:
        return "W"
    elif gf < ga:
        return "L"
    return "D"


def aggregate_team_stats(
    fixtures: list[dict],
    team_id: int,
    last_x: int = 10,
    home_away: str = "all",  # "all", "home", "away"
    for_against: str = "for",  # "for", "against"
) -> dict[str, Any]:
    """Aggregate statistics for a team across multiple fixtures.

    Returns:
        {
            "matches_analyzed": int,
            "form": "WWDLW",
            "stats": {
                "corners": {"total": 45, "avg": 4.5, "per_match": [5, 3, ...]},
                ...
            },
            "goals": {"total_for": 15, "total_against": 8, "avg_for": 1.5, "avg_against": 0.8},
        }
    """
    # Filter by home/away
    filtered = []
    for fix in fixtures:
        state = fix.get("state", {})
        state_name = ""
        if isinstance(state, dict):
            state_name = state.get("state", state.get("developer_name", ""))
        # Only include finished matches
        if state_name and state_name.upper() not in ("FT", "AET", "FT_PEN", "FINISHED"):
            continue

        if home_away == "home" and not is_home_team(fix, team_id):
            continue
        if home_away == "away" and is_home_team(fix, team_id):
            continue
        filtered.append(fix)

    # Limit to last X
    # Sort by starting_at descending
    filtered.sort(key=lambda f: f.get("starting_at", ""), reverse=True)
    filtered = filtered[:last_x]

    if not filtered:
        return {
            "matches_analyzed": 0,
            "form": "",
            "stats": {},
            "goals": {"total_for": 0, "total_against": 0, "avg_for": 0, "avg_against": 0},
        }

    # Build aggregates
    all_stats: dict[str, list[float]] = defaultdict(list)
    form_results = []
    total_goals_for = 0
    total_goals_against = 0

    for fix in filtered:
        form_results.append(get_result(fix, team_id))
        score_data = extract_scores(fix, team_id)
        total_goals_for += score_data["goals_for"]
        total_goals_against += score_data["goals_against"]

        match_stats = extract_fixture_stats(fix, team_id)
        if for_against == "against":
            # Get opponent's stats
            opponents = [
                p for p in fix.get("participants", [])
                if int(p.get("id", 0)) != int(team_id)
            ]
            if opponents:
                match_stats = extract_fixture_stats(fix, int(opponents[0]["id"]))

        for stat_name, val in match_stats.items():
            all_stats[stat_name].append(val)

    count = len(filtered)
    aggregated_stats = {}
    for stat_name, values in all_stats.items():
        total = sum(values)
        aggregated_stats[stat_name] = {
            "total": round(total, 1),
            "avg": round(total / count, 2) if count else 0,
            "per_match": values,
            "min": min(values) if values else 0,
            "max": max(values) if values else 0,
        }

    return {
        "matches_analyzed": count,
        "form": "".join(form_results),
        "stats": aggregated_stats,
        "goals": {
            "total_for": total_goals_for,
            "total_against": total_goals_against,
            "avg_for": round(total_goals_for / count, 2) if count else 0,
            "avg_against": round(total_goals_against / count, 2) if count else 0,
        },
    }


def build_league_stats_table(
    standings_data: list[dict],
    team_fixtures: dict[int, list[dict]],
    stat_category: str = "overview",
    last_x: int = 10,
    home_away: str = "all",
    for_against: str = "for",
) -> list[dict]:
    """Build a sortable stats table for a league.

    Args:
        standings_data: League standings with team info.
        team_fixtures: Dict mapping team_id -> list of fixtures.
        stat_category: One of STAT_CATEGORIES keys.
        last_x: Number of recent matches.
        home_away: Filter.
        for_against: For or against.

    Returns:
        List of dicts with team info + stat columns.
    """
    category = STAT_CATEGORIES.get(stat_category, STAT_CATEGORIES["overview"])
    fields = category["fields"]
    rows = []

    for standing in standings_data:
        participant = standing.get("participant", {})
        if not participant:
            continue
        team_id = int(participant.get("id", 0))
        team_name = participant.get("name", "Unknown")
        team_image = participant.get("image_path", "")

        fixtures = team_fixtures.get(team_id, [])
        agg = aggregate_team_stats(fixtures, team_id, last_x, home_away, for_against)

        row = {
            "team_id": team_id,
            "team_name": team_name,
            "team_image": team_image,
            "matches": agg["matches_analyzed"],
            "form": agg["form"],
            "goals_for": agg["goals"]["total_for"],
            "goals_against": agg["goals"]["total_against"],
            "avg_goals_for": agg["goals"]["avg_for"],
            "avg_goals_against": agg["goals"]["avg_against"],
        }

        for field in fields:
            stat = agg["stats"].get(field, {})
            row[f"{field}_total"] = stat.get("total", 0)
            row[f"{field}_avg"] = stat.get("avg", 0)

        rows.append(row)

    return rows
