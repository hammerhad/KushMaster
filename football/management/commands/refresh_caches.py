"""
Management command to refresh SportMonks caches.

Usage:
    python manage.py refresh_caches
    python manage.py refresh_caches --fixtures --standings
    python manage.py refresh_caches --league-id 8

Suitable for cron jobs:
    */5 * * * * cd /app && python manage.py refresh_caches --fixtures
    */15 * * * * cd /app && python manage.py refresh_caches --standings
"""

import logging
from datetime import date, timedelta

from django.core.management.base import BaseCommand

from football.services.sportmonks import SportMonksError, get_client

logger = logging.getLogger("football")


class Command(BaseCommand):
    help = "Refresh SportMonks API caches (fixtures, standings, countries)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--fixtures", action="store_true", help="Refresh upcoming fixtures cache"
        )
        parser.add_argument(
            "--standings", action="store_true", help="Refresh league standings cache"
        )
        parser.add_argument(
            "--countries", action="store_true", help="Refresh countries/leagues cache"
        )
        parser.add_argument(
            "--all", action="store_true", help="Refresh all caches"
        )
        parser.add_argument(
            "--league-id", type=int, help="Specific league ID to refresh"
        )

    def handle(self, *args, **options):
        client = get_client()
        do_all = options["all"]
        successes = 0
        errors = 0

        if do_all or options["countries"]:
            self.stdout.write("Refreshing countries...")
            try:
                countries = client.get_countries()
                self.stdout.write(
                    self.style.SUCCESS(f"  Loaded {len(countries)} countries")
                )
                successes += 1
            except SportMonksError as e:
                self.stdout.write(self.style.ERROR(f"  Error: {e}"))
                errors += 1

        if do_all or options["fixtures"]:
            self.stdout.write("Refreshing upcoming fixtures...")
            try:
                today = date.today()
                end = today + timedelta(days=7)
                fixtures = client.get_fixtures_by_date_range(
                    today.isoformat(), end.isoformat()
                )
                self.stdout.write(
                    self.style.SUCCESS(f"  Loaded {len(fixtures)} fixtures")
                )
                successes += 1
            except SportMonksError as e:
                self.stdout.write(self.style.ERROR(f"  Error: {e}"))
                errors += 1

        if do_all or options["standings"]:
            league_id = options.get("league_id")
            if league_id:
                self._refresh_standings(client, league_id)
            else:
                self.stdout.write(
                    "Refreshing standings (provide --league-id for specific league)..."
                )
                self.stdout.write(
                    self.style.WARNING("  No league ID specified, skipping standings")
                )

        if not any([do_all, options["fixtures"], options["standings"], options["countries"]]):
            # Default: refresh everything
            self.stdout.write("No specific option given. Refreshing fixtures and countries...")
            try:
                countries = client.get_countries()
                self.stdout.write(
                    self.style.SUCCESS(f"  Countries: {len(countries)}")
                )
                successes += 1
            except SportMonksError as e:
                self.stdout.write(self.style.ERROR(f"  Countries error: {e}"))
                errors += 1

            try:
                today = date.today()
                end = today + timedelta(days=3)
                fixtures = client.get_fixtures_by_date_range(
                    today.isoformat(), end.isoformat()
                )
                self.stdout.write(
                    self.style.SUCCESS(f"  Fixtures: {len(fixtures)}")
                )
                successes += 1
            except SportMonksError as e:
                self.stdout.write(self.style.ERROR(f"  Fixtures error: {e}"))
                errors += 1

        self.stdout.write(
            f"\nDone. Successes: {successes}, Errors: {errors}"
        )

    def _refresh_standings(self, client, league_id):
        self.stdout.write(f"Refreshing standings for league {league_id}...")
        try:
            league = client.get_league_by_id(league_id)
            current_season = league.get("currentSeason") or league.get("currentseason") or {}
            season_id = current_season.get("id")
            if season_id:
                standings = client.get_standings(season_id)
                self.stdout.write(
                    self.style.SUCCESS(f"  Loaded standings ({len(standings)} groups)")
                )
            else:
                self.stdout.write(self.style.WARNING("  No current season found"))
        except SportMonksError as e:
            self.stdout.write(self.style.ERROR(f"  Error: {e}"))
