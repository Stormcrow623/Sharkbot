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

def get_last_3_games_stats():
    sched = requests.get("https://api-web.nhle.com/v1/club-schedule-season/SJS/now", timeout=120).json()
    completed = [g for g in sched.get("games", []) if g.get("gameState") in ("OFF", "FINAL")]
    last_3 = completed[-3:]
    if not last_3:
        return "No completed games found."

    totals = {}
    game_lines = []

    for g in last_3:
        gid = g["id"]
        opp = g["awayTeam"]["abbrev"] if g["homeTeam"]["abbrev"] == "SJS" else g["homeTeam"]["abbrev"]
        date = g["gameDate"]
        box = requests.get(f"https://api-web.nhle.com/v1/gamecenter/{gid}/boxscore", timeout=120).json()

        is_home = box["homeTeam"]["abbrev"] == "SJS"
        sjs_team = box["homeTeam"] if is_home else box["awayTeam"]
        opp_team = box["awayTeam"] if is_home else box["homeTeam"]
        game_lines.append(f"{date}: SJS {sjs_team.get('score', 0)} - {opp} {opp_team.get('score', 0)}")

        pbg = box.get("playerByGameStats", {})
        sjs_players = pbg.get("homeTeam" if is_home else "awayTeam", {})
        for group in ("forwards", "defense"):
            for p in sjs_players.get(group, []):
                name = p.get("name", {}).get("default", "Unknown")
                if name not in totals:
                    totals[name] = {"G": 0, "A": 0, "SOG": 0, "GP": 0}
                totals[name]["G"] += p.get("goals", 0)
                totals[name]["A"] += p.get("assists", 0)
                totals[name]["SOG"] += p.get("sog", 0)
                totals[name]["GP"] += 1

    # Format player lines sorted by points then SOG
    player_lines = []
    for name, s in sorted(totals.items(), key=lambda x: (x[1]["G"] + x[1]["A"], x[1]["SOG"]), reverse=True):
        if s["G"] > 0 or s["A"] > 0 or s["SOG"] >= 4:
            player_lines.append(f"{name}: {s['G']}G, {s['A']}A, {s['SOG']} SOG ({s['GP']} GP)")

    return "Last 3 Results:\n" + "\n".join(game_lines) + "\n\nPlayer Totals (Last 3 Games):\n" + "\n".join(player_lines)

def generate_brief(standings_text, schedule_text, recent_stats_text):
    prompt = f"""
You are a sharp, energetic NHL playoff analyst writing a daily Discord update for two friends who have a $100 bet on the San Jose Sharks (SJS) to make the playoffs.

Today's date: {TODAY}

Here are the current Western Conference standings (sorted by points):
{standings_text}

Here is today's full NHL schedule (in MST):
{schedule_text}

Here are San Jose's last 3 games and individual player stats (Goals, Assists, Shots on Goal):
{recent_stats_text}

Write a punchy, scannable Discord message (under 1,900 characters so it fits in one Discord post) with these exact sections:
1. **🦈 Sharks Playoff Pulse**: San Jose's exact record, points, Western Conference rank, streak, and how many points out of a Wild Card / Pacific playoff spot they are.
2. **🎯 Teams to Catch**: Briefly list the 3–4 teams directly ahead of San Jose in the standings (and their records/points).
3. **📅 Today's Sharks Game**: State whether SJS plays today (opponent and MST start time) or if they're off.
4. **🍿 Games That Matter Today (Rooting Guide)**: From today's schedule, highlight every game involving the Sharks OR the Western Conference/Pacific teams right ahead of them, and clearly tell us who to root for (and why it helps SJS climb the standings). If none of the relevant teams play today, say so briefly.
5. **🔥 Last 3 Games: Hot Sticks & Due to Score**: Summarize who scored goals and got assists over the last 3 games, AND highlight 2–3 players with high shots on goal (SOG) and/or assists who haven't scored a goal yet (players playing well and due for a goal).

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
    recent_stats_text = get_last_3_games_stats()
    brief = generate_brief(standings_text, schedule_text, recent_stats_text)
    post_to_discord(brief)
    print("Posted Sharks daily brief to Discord!")
