"""Gemini AI integration for game analysis chat."""

import json
import logging

from django.conf import settings

logger = logging.getLogger("ai")

SYSTEM_PROMPT = """You are an expert football/soccer analyst assistant for StatsHub. You analyze match data to provide actionable insights.

You will receive a JSON blob containing:
- fixture: match metadata (league, date, venue, referee)
- participants: the two teams
- team_stats: aggregated stats for each team over recent matches (for/against)
- h2h: head-to-head historical stats between the teams
- form: recent form strings (W/D/L)

When answering questions:

1. **Concise Answer**: Give a direct, clear answer to the question.

2. **Reasoning**: Provide 3-5 bullet points explaining your analysis. Cite specific data points from the JSON (e.g., "Team A averages 5.2 corners per game over last 10 matches").

3. **What Would Change My Mind**: List 1-3 factors that could alter your analysis (e.g., "If key player X is injured", "If weather conditions change").

4. **Risk Notes** (if applicable): Flag any limitations like small sample size, missing stats, or unusual circumstances.

Be data-driven. Never make claims you can't support from the provided data. If data is insufficient, say so clearly.
Do NOT give gambling advice. Provide statistical analysis only."""


def build_game_context(fixture: dict, team_stats: dict, h2h_stats: dict) -> dict:
    """Build the context JSON blob sent to Gemini."""
    participants = fixture.get("participants", [])

    context = {
        "fixture": {
            "id": fixture.get("id"),
            "league": _safe_get(fixture, "league", {}),
            "starting_at": fixture.get("starting_at", ""),
            "venue": _safe_get(fixture, "venue", {}),
            "referee": _safe_get(fixture, "referee", {}),
            "state": _safe_get(fixture, "state", {}),
        },
        "participants": [
            {"id": p.get("id"), "name": p.get("name"), "short_code": p.get("short_code")}
            for p in participants
        ],
        "team_stats": {},
        "h2h": {},
    }

    for tid, data in team_stats.items():
        team = data.get("team", {})
        agg = data.get("agg", {})
        context["team_stats"][str(tid)] = {
            "name": team.get("name", ""),
            "matches_analyzed": agg.get("matches_analyzed", 0),
            "form": agg.get("form", ""),
            "goals": agg.get("goals", {}),
            "stats": agg.get("stats", {}),
        }

    for tid, data in h2h_stats.items():
        team = data.get("team", {})
        agg = data.get("agg", {})
        context["h2h"][str(tid)] = {
            "name": team.get("name", ""),
            "matches_analyzed": agg.get("matches_analyzed", 0),
            "form": agg.get("form", ""),
            "goals": agg.get("goals", {}),
            "stats": agg.get("stats", {}),
        }

    return context


def _safe_get(d: dict, key: str, default=None):
    """Safely get nested data, handling None and non-dict values."""
    val = d.get(key, default)
    if val is None:
        return default
    return val


def ask_gemini(question: str, game_context: dict, chat_history: list | None = None) -> str:
    """Send a question + game context to Gemini and return the response.

    Returns HTML-formatted response string.
    """
    api_key = settings.GEMINI_API_KEY
    if not api_key:
        return "<p class='text-red-400'>Gemini API key not configured. Set GEMINI_API_KEY in environment.</p>"

    try:
        import google.generativeai as genai

        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(
            model_name=settings.GEMINI_MODEL,
            system_instruction=SYSTEM_PROMPT,
        )

        # Build the prompt
        context_json = json.dumps(game_context, indent=2, default=str)
        prompt = f"""Game Data:
```json
{context_json}
```

User Question: {question}

Provide your analysis following the required format (Concise Answer, Reasoning bullets, What Would Change My Mind, Risk Notes if applicable). Use markdown formatting."""

        # Include chat history if available
        history = []
        if chat_history:
            for msg in chat_history[-6:]:  # Last 6 messages for context
                role = "user" if msg["role"] == "user" else "model"
                history.append({"role": role, "parts": [msg["content"]]})

        chat = model.start_chat(history=history)
        response = chat.send_message(prompt)

        return _markdown_to_html(response.text)

    except Exception as e:
        logger.error("Gemini API error: %s", e)
        return f"<p class='text-red-400'>AI analysis error: {_escape_html(str(e))}</p>"


def _escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _markdown_to_html(text: str) -> str:
    """Simple markdown to HTML conversion for AI responses."""
    import re

    lines = text.split("\n")
    html_lines = []
    in_list = False

    for line in lines:
        stripped = line.strip()

        if not stripped:
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            html_lines.append("")
            continue

        # Headers
        if stripped.startswith("### "):
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            html_lines.append(f"<h4 class='text-indigo-300 font-semibold mt-3 mb-1'>{_escape_html(stripped[4:])}</h4>")
            continue
        if stripped.startswith("## "):
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            html_lines.append(f"<h3 class='text-indigo-200 font-bold mt-4 mb-2'>{_escape_html(stripped[3:])}</h3>")
            continue
        if stripped.startswith("# "):
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            html_lines.append(f"<h2 class='text-indigo-100 font-bold mt-4 mb-2 text-lg'>{_escape_html(stripped[2:])}</h2>")
            continue

        # Bullet points
        if stripped.startswith("- ") or stripped.startswith("* "):
            if not in_list:
                html_lines.append("<ul class='list-disc list-inside space-y-1 text-gray-300'>")
                in_list = True
            content = _escape_html(stripped[2:])
            # Bold
            content = re.sub(r'\*\*(.+?)\*\*', r'<strong class="text-white">\1</strong>', content)
            html_lines.append(f"<li>{content}</li>")
            continue

        if in_list:
            html_lines.append("</ul>")
            in_list = False

        # Regular paragraph
        content = _escape_html(stripped)
        content = re.sub(r'\*\*(.+?)\*\*', r'<strong class="text-white">\1</strong>', content)
        content = re.sub(r'`(.+?)`', r'<code class="bg-gray-700 px-1 rounded text-indigo-300">\1</code>', content)
        html_lines.append(f"<p class='text-gray-300 mb-2'>{content}</p>")

    if in_list:
        html_lines.append("</ul>")

    return "\n".join(html_lines)
