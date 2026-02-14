"""Global context processors for all templates."""

import logging

from football.services.sportmonks import get_client, SportMonksError

logger = logging.getLogger("football")


def global_context(request):
    """Provide countries + leagues for sidebar on every page."""
    countries = []
    try:
        client = get_client()
        countries = client.get_countries()
    except SportMonksError as e:
        logger.warning("Failed to load countries for sidebar: %s", e)
    except Exception as e:
        logger.warning("Unexpected error loading sidebar countries: %s", e)

    return {
        "sidebar_countries": countries,
        "site_name": "StatsHub",
    }
