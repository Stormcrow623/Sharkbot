import os
import datetime
import requests
from zoneinfo import ZoneInfo

# Timezone set to Arizona (MST)
LOCAL_TZ = ZoneInfo("America/Phoenix")
TODAY = datetime.datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
DISCORD_WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"]

def get_nhl_data():
    # 1. Fetch current standings
    standings_resp = requests.get("https://api-web.nhle.com/v1/standings/now", timeout=120).json()
    west_teams = [
        t for t in standings_resp.get("standings", [])
        if t.get("conferenceAbbrev") == "W"
    ]
    # Sort Western Conference by points, then points %, then RW
    west_teams.sort(key=lambda x: (x.get("points", 0), x.get("pointPctg", 0)), reverse=True)

    standings_summary = []
    for idx, t in enumerate(west_teams, start=1):
        abbrev = t.get("teamAbbrev", {}).get("default", "")
        pts = t.get("points", 0)
        gp = t.get("gamesPlayed", 0)
        div = t.get("divisionAbbrev", "")
        record = f"{t.get('wins', 0)}-{t.get('losses', 0)}-{t.get('otLosses', 0)}"
        streak = f"{t.get('streakCode', '')}{t.get('streakCount', '')}"
        standings_summary.append(
            f"{idx}. {abbrev} ({div}) | {record} | {pts} pts in {gp} GP | Streak: {streak}"
        )

    # 2. Fetch today's NHL schedule
    sched_resp = requests.get(f"https://api-web.nhle.com/v1/schedule/{TODAY}", timeout=120).json()
    todays_games = []
    for week in sched_resp.get("gameWeek", []):
        if week.get("date") == TODAY:
            for g in week.get("games", []):
                away = g.get("awayTeam", {}).get("abbrev", "")
                home = g.get("homeTeam", {}).get("abbrev", "")
                start_utc = g.get("startTimeUTC", "")
                # Convert UTC time to MST
                try:
                    dt = datetime.datetime.fromisoformat(start_utc.replace("Z", "+00:00")).astimezone(LOCAL_TZ)
                    time_str = dt.strftime("%-I:%M %p MST")
                except Exception:
                    time_str = start_utc
                todays_games.append(f"{away} @ {home} — {time_str}")

    return "\n".join(standings_summary), "\n".join(todays_games) or "No NHL games scheduled today."

def generate_brief(standings_text, schedule_text):
    prompt = f"""
You are a sharp, energetic NHL playoff analyst writing a daily Discord update for two friends who have a $100 bet on the San Jose Sharks (SJS) to make the playoffs.

Today's date: {TODAY}

Here are the current Western Conference standings (sorted by points):
{standings_text}

Here is today's full NHL schedule (in MST):
{schedule_text}

Write a punchy, scannable Discord message (under 1,800 characters so it fits in one Discord post) with these exact sections:
1. **🦈 Sharks Playoff Pulse**: San Jose's exact record, points, Western Conference rank, streak, and how many points out of a Wild Card / Pacific playoff spot they are.
2. **🎯 Teams to Catch**: Briefly list the 3–4 teams directly ahead of San Jose in the standings (and their records/points).
3. **📅 Today's Sharks Game**: State whether SJS plays today (opponent and MST start time) or if they're off.
4. **🍿 Games That Matter Today (Rooting Guide)**: From today's schedule, highlight every game involving the Sharks OR the Western Conference/Pacific teams right ahead of them, and clearly tell us who to root for (and why it helps SJS climb the standings). If none of the relevant teams play today, say so briefly.

Keep it crisp, use Discord markdown/bolding, and no fluff.
"""
    payload = {"contents": [{"parts": [{"text": prompt}]}]}
    models = ["gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash"]
    last_error = None
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
        r = requests.post(url, json=payload, timeout=120)
        resp = r.json()
        if "candidates" in resp:
            return resp["candidates"][0]["content"]["parts"][0]["text"]
        last_error = f"{model}: HTTP {r.status_code} | {resp}"
    raise RuntimeError(f"All Gemini models failed. Last error: {last_error}")
    
def post_to_discord(message):
    # Discord webhook limit is 2,000 chars per message
    if len(message) > 1950:
        message = message[:1945] + "..."
    resp = requests.post(DISCORD_WEBHOOK_URL, json={"content": message}, timeout=15)
    resp.raise_for_status()

if __name__ == "__main__":
    standings_text, schedule_text = get_nhl_data()
    brief = generate_brief(standings_text, schedule_text)
    post_to_discord(brief)
    print("Posted Sharks daily brief to Discord!")
