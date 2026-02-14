"""AI app views – Gemini game assistant endpoint."""

import json
import logging

from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_POST

from football.services.aggregator import aggregate_team_stats
from football.services.sportmonks import SportMonksError, get_client

from .models import ChatMessage
from .services.gemini import ask_gemini, build_game_context

logger = logging.getLogger("ai")


@require_POST
def fixture_ask(request, fixture_id: int):
    """POST /ai/fixtures/<id>/ask – Ask Gemini about a game.

    Expects form data with 'question' field.
    Returns HTML snippet for HTMX swap.
    """
    question = request.POST.get("question", "").strip()
    if not question:
        return HttpResponse(
            "<p class='text-red-400'>Please enter a question.</p>",
            content_type="text/html",
        )

    # Ensure session
    if not request.session.session_key:
        request.session.create()
    session_key = request.session.session_key

    client = get_client()
    fixture = {}
    team_stats = {}
    h2h_stats = {}

    try:
        fixture = client.get_fixture_by_id(fixture_id)
        participants = fixture.get("participants", [])

        if len(participants) >= 2:
            for team in participants:
                tid = team.get("id")
                team_fixtures = client.get_fixtures_by_team(tid)
                agg = aggregate_team_stats(team_fixtures, tid, 10, "all", "for")
                team_stats[tid] = {"team": team, "agg": agg}

            # H2H
            t1, t2 = participants[0]["id"], participants[1]["id"]
            h2h_fixtures = client.get_head_to_head(t1, t2)
            for team in participants:
                tid = team.get("id")
                h2h_agg = aggregate_team_stats(h2h_fixtures, tid, 10, "all", "for")
                h2h_stats[tid] = {"team": team, "agg": h2h_agg}

    except SportMonksError as e:
        logger.error("Failed to fetch fixture data for AI: %s", e)

    game_context = build_game_context(fixture, team_stats, h2h_stats)

    # Load recent chat history
    history = list(
        ChatMessage.objects.filter(session_key=session_key, fixture_id=fixture_id)
        .order_by("-created_at")[:10]
        .values("role", "content")
    )
    history.reverse()

    # Save user message
    ChatMessage.objects.create(
        session_key=session_key,
        fixture_id=fixture_id,
        role="user",
        content=question,
    )

    # Ask Gemini
    response_html = ask_gemini(question, game_context, chat_history=history)

    # Save assistant response
    ChatMessage.objects.create(
        session_key=session_key,
        fixture_id=fixture_id,
        role="assistant",
        content=response_html,
    )

    # Return chat HTML
    html = f"""
    <div class="mb-4">
        <div class="flex items-start gap-2 mb-2">
            <span class="inline-flex items-center justify-center w-6 h-6 rounded-full bg-indigo-600 text-xs font-bold text-white shrink-0">Q</span>
            <p class="text-gray-200">{_escape_html(question)}</p>
        </div>
        <div class="flex items-start gap-2">
            <span class="inline-flex items-center justify-center w-6 h-6 rounded-full bg-emerald-600 text-xs font-bold text-white shrink-0">A</span>
            <div class="text-sm leading-relaxed">{response_html}</div>
        </div>
    </div>
    """

    return HttpResponse(html, content_type="text/html")


def _escape_html(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
