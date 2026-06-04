# -*- coding: utf-8 -*-
"""
JARVIS v13 — Data Bridge
═══════════════════════════════════════════════════════════════════════════════
Ingests live data feeds, filters for relevance to the user,
and surfaces only what matters via proactive alerts.

Feeds: News, Crypto, Sports, Weather, Traffic, GitHub, RSS/Reddit
No raw dumping — JARVIS curates based on user profile.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

import requests

try:
    import feedparser
    _HAS_FEEDPARSER = True
except Exception:
    _HAS_FEEDPARSER = False


class DataBridge:
    """
    Live data ingestion with user-relevance filtering.

    Feeds:
        - news_headlines() — NewsAPI + DuckDuckGo fallback
        - crypto_prices() — CoinGecko
        - sports_scores() — ESPN NFL
        - weather_current() — Open-Meteo
        - traffic_conditions() — TomTom Traffic + local JSON fallback
        - github_activity() — GitHub REST API (public repos)
        - rss_reddit() — RSS/Reddit via feedparser or requests+ET

    All heavy dependencies are optional.
    """

    def __init__(
        self,
        user_profile: dict[str, Any] | None = None,
        cache_dir: Path | None = None,
    ):
        self.profile = user_profile or {}
        self.cache_dir = cache_dir or Path("outputs/data_cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._last_poll: dict[str, float] = {}
        self._cache: dict[str, Any] = {}

    # ── Core: fetch + filter ────────────────────────────────────────────────────

    def fetch(
        self,
        source: str,
        url: str,
        parser: Callable[[dict | str], list[dict]],
        poll_interval: float = 300.0,
        extra_headers: dict[str, str] | None = None,
    ) -> list[dict]:
        """
        Fetch data from a source, with caching and rate limiting.
        Returns filtered items relevant to the user.
        """
        now = time.time()
        last = self._last_poll.get(source, 0)
        if now - last < poll_interval:
            return self._cache.get(source, [])

        self._last_poll[source] = now

        headers = {"User-Agent": "JARVIS-v13/1.0"}
        if extra_headers:
            headers.update(extra_headers)

        try:
            resp = requests.get(url, timeout=15, headers=headers)
            resp.raise_for_status()
            data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else resp.text
            items = parser(data)
            filtered = self._filter_relevance(items)
            self._cache[source] = filtered
            return filtered
        except Exception as e:
            print(f"  [DataBridge] {source} fetch failed: {e}", flush=True)
            return self._cache.get(source, [])

    def _filter_relevance(self, items: list[dict]) -> list[dict]:
        """Score each item against user profile, return top relevant."""
        if not self.profile:
            return items[:5]  # no profile = return top 5

        keywords = self.profile.get("interests", [])
        tickers = self.profile.get("tickers", [])
        teams = self.profile.get("teams", [])
        routes = self.profile.get("commute_routes", [])

        # If profile exists but has no relevance filters, return top items
        if not any([keywords, tickers, teams, routes]):
            return items[:5]

        scored = []
        for item in items:
            score = 0
            text = json.dumps(item).lower()

            for kw in keywords:
                if kw.lower() in text:
                    score += 2
            for t in tickers:
                if t.lower() in text:
                    score += 3
            for team in teams:
                if team.lower() in text:
                    score += 3
            for route in routes:
                if route.lower() in text:
                    score += 2

            if score > 0:
                scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:10]]

    # ── Feed-specific fetchers ──────────────────────────────────────────────────

    def news_headlines(self, query: str = "finance technology", limit: int = 5) -> list[dict]:
        """
        Fetch news headlines via NewsAPI, Google News RSS, or BBC RSS.
        No API key required for RSS fallbacks.
        """
        api_key = self.profile.get("news_api_key", "")
        if api_key:
            url = f"https://newsapi.org/v2/everything?q={query}&sortBy=publishedAt&pageSize={limit}&apiKey={api_key}"
            def parser(data):
                return [
                    {"title": a.get("title"), "source": a.get("source", {}).get("name"), "url": a.get("url")}
                    for a in data.get("articles", [])
                ]
            return self.fetch("news", url, parser, poll_interval=300)

        # Fallback 1: Google News RSS (no API key)
        # Force refresh — don't serve stale cached headlines on explicit request
        self._last_poll.pop("news_google", None)
        self._last_poll.pop("news_bbc", None)

        def _rss_parser(text: str) -> list[dict]:
            import re
            results = []
            for m in re.finditer(r'<item>.*?<title>(.*?)</title>.*?<link>(.*?)</link>.*?</item>', text, re.DOTALL):
                title = re.sub(r'<!\[CDATA\[|\]\]>', '', m.group(1)).strip()
                url = re.sub(r'<!\[CDATA\[|\]\]>', '', m.group(2)).strip()
                if title and url:
                    results.append({"title": title, "source": "Google News", "url": url})
            return results[:limit]

        try:
            url = "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"
            items = self.fetch("news_google", url, _rss_parser, poll_interval=300)
            if items:
                return items
        except Exception:
            pass

        try:
            url = "http://feeds.bbci.co.uk/news/world/rss.xml"
            def bbc_parser(text: str) -> list[dict]:
                import re
                results = []
                for m in re.finditer(r'<item>.*?<title>(.*?)</title>.*?<link>(.*?)</link>.*?</item>', text, re.DOTALL):
                    title = re.sub(r'<!\[CDATA\[|\]\]>', '', m.group(1)).strip()
                    url = re.sub(r'<!\[CDATA\[|\]\]>', '', m.group(2)).strip()
                    if title and url:
                        results.append({"title": title, "source": "BBC", "url": url})
                return results[:limit]
            items = self.fetch("news_bbc", url, bbc_parser, poll_interval=300)
            if items:
                return items
        except Exception:
            pass

        return []

    def crypto_prices(self, symbols: list[str] | None = None) -> list[dict]:
        """Fetch crypto prices from CoinGecko (no API key needed)."""
        symbols = symbols or self.profile.get("crypto_watchlist", ["bitcoin", "ethereum"])
        ids = ",".join(symbols)
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={ids}&vs_currencies=usd&include_24hr_change=true"

        def parser(data):
            results = []
            for coin, info in data.items():
                results.append({
                    "symbol": coin,
                    "price": info.get("usd"),
                    "change_24h": info.get("usd_24h_change"),
                })
            return results

        return self.fetch("crypto", url, parser, poll_interval=60)

    def sports_scores(self, team: str | None = None) -> list[dict]:
        """
        Fetch sports scores.
        Uses TheSportsDB (free tier) or ESPN API if configured.
        """
        # ESPN Scoreboard (no key needed, public API)
        url = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
        def parser(data):
            games = []
            for event in data.get("events", []):
                comp = event.get("competitions", [{}])[0]
                teams = comp.get("competitors", [])
                if len(teams) >= 2:
                    games.append({
                        "home": teams[0].get("team", {}).get("displayName"),
                        "away": teams[1].get("team", {}).get("displayName"),
                        "home_score": teams[0].get("score"),
                        "away_score": teams[1].get("score"),
                        "status": event.get("status", {}).get("type", {}).get("description"),
                    })
            return games
        return self.fetch("sports", url, parser, poll_interval=300)

    # Major city coordinates for quick lookup
    _CITY_COORDS = {
        "new york": (40.71, -74.01),
        "miami": (25.76, -80.19),
        "los angeles": (34.05, -118.24),
        "chicago": (41.88, -87.63),
        "houston": (29.76, -95.37),
        "phoenix": (33.45, -112.07),
        "philadelphia": (39.95, -75.17),
        "san antonio": (29.42, -98.49),
        "san diego": (32.72, -117.16),
        "dallas": (32.78, -96.80),
        "san jose": (37.34, -121.89),
        "austin": (30.27, -97.74),
        "jacksonville": (30.33, -81.66),
        "fort worth": (32.76, -97.33),
        "columbus": (39.96, -83.00),
        "charlotte": (35.23, -80.84),
        "indianapolis": (39.77, -86.16),
        "san francisco": (37.77, -122.42),
        "seattle": (47.61, -122.33),
        "denver": (39.74, -104.99),
        "washington": (38.91, -77.04),
        "boston": (42.36, -71.06),
        "el paso": (31.76, -106.49),
        "detroit": (42.33, -83.05),
        "nashville": (36.16, -86.78),
        "portland": (45.52, -122.68),
        "oklahoma city": (35.47, -97.52),
        "las vegas": (36.17, -115.14),
        "louisville": (38.25, -85.76),
        "baltimore": (39.29, -76.61),
        "milwaukee": (43.04, -87.91),
        "albuquerque": (35.08, -106.65),
        "tucson": (32.22, -110.93),
        "fresno": (36.74, -119.79),
        "sacramento": (38.58, -121.49),
        "mesa": (33.42, -111.83),
        "kansas city": (39.10, -94.58),
        "atlanta": (33.75, -84.39),
        "long beach": (33.77, -118.19),
        "colorado springs": (38.83, -104.82),
        "raleigh": (35.78, -78.64),
        "omaha": (41.26, -95.94),
        "london": (51.51, -0.13),
        "paris": (48.86, 2.35),
        "berlin": (52.52, 13.41),
        "tokyo": (35.68, 139.69),
        "sydney": (-33.87, 151.21),
        "toronto": (43.65, -79.38),
        "vancouver": (49.28, -123.12),
        "mexico city": (19.43, -99.13),
        "sao paulo": (-23.55, -46.63),
        "mumbai": (19.08, 72.88),
        "delhi": (28.61, 77.21),
        "shanghai": (31.23, 121.47),
        "beijing": (39.90, 116.41),
        "singapore": (1.35, 103.82),
        "dubai": (25.20, 55.27),
        "hong kong": (22.32, 114.17),
        "rome": (41.90, 12.50),
        "madrid": (40.42, -3.70),
        "amsterdam": (52.37, 4.90),
        "moscow": (55.76, 37.62),
        "cairo": (30.04, 31.24),
        "johannesburg": (-26.20, 28.05),
    }

    def _resolve_coords(self, city: str) -> tuple[float, float] | None:
        """Resolve city name to lat/lon. Uses built-in dict + Open-Meteo geocoding API."""
        key = city.lower().strip()
        if key in self._CITY_COORDS:
            return self._CITY_COORDS[key]
        # Try Open-Meteo geocoding (free, no key)
        try:
            url = f"https://geocoding-api.open-meteo.com/v1/search?name={city.replace(' ', '+')}&count=1"
            resp = requests.get(url, timeout=10, headers={"User-Agent": "JARVIS-v13/1.0"})
            data = resp.json()
            results = data.get("results", [])
            if results:
                return (results[0]["latitude"], results[0]["longitude"])
        except Exception:
            pass
        return None

    def weather_current(self, city: str | None = None) -> dict | None:
        """Fetch current weather via Open-Meteo (free, no key)."""
        city = city or self.profile.get("location", "New York")
        coords = self._resolve_coords(city)
        if coords is None:
            coords = (40.71, -74.01)  # NYC fallback

        lat, lon = coords
        url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current_weather=true"

        def parser(data):
            cw = data.get("current_weather", {})
            return [{
                "temperature": cw.get("temperature"),
                "wind_speed": cw.get("windspeed"),
                "weather_code": cw.get("weathercode"),
                "city": city,
            }]

        # Use city-specific cache key so different locations don't collide
        source_key = f"weather_{lat:.2f}_{lon:.2f}"
        results = self.fetch(source_key, url, parser, poll_interval=600)
        return results[0] if results else None

    def traffic_conditions(self, city: str | None = None) -> list[dict]:
        """
        Fetch traffic incidents via TomTom Traffic API.
        Falls back to a local JSON cache if no API key.
        """
        city = city or self.profile.get("location", "New York")
        coords = self._resolve_coords(city)
        if coords is None:
            coords = (40.71, -74.01)
        lat, lon = coords

        api_key = self.profile.get("tomtom_api_key", "")
        if api_key:
            delta = 0.08
            bbox = f"{lon - delta},{lat - delta},{lon + delta},{lat + delta}"
            url = (
                f"https://api.tomtom.com/traffic/services/5/incidentDetails"
                f"?key={api_key}&bbox={bbox}"
                f"&fields={{incidents{{type,geometry{{type,coordinates}},properties{{iconCategory,description,from,to,length}}}}}}"
                f"&language=en-US&timeValidityFilter=present"
            )

            def parser(data):
                incidents = []
                for inc in data.get("incidents", []):
                    props = inc.get("properties", {})
                    incidents.append({
                        "type": "incident",
                        "category": props.get("iconCategory"),
                        "description": props.get("description"),
                        "from": props.get("from"),
                        "to": props.get("to"),
                        "length": props.get("length"),
                        "city": city,
                    })
                return incidents

            return self.fetch("traffic", url, parser, poll_interval=300)

        # Fallback: local JSON cache
        cache_file = self.cache_dir / "traffic_fallback.json"
        if cache_file.exists():
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                print(f"  [DataBridge] traffic fallback read failed: {e}", flush=True)
        return []

    def github_activity(self, max_repos: int = 3) -> list[dict]:
        """
        Fetch recent commits from watched repos via GitHub REST API.
        No authentication required for public repos.
        """
        username = self.profile.get("github_username", "")
        if not username:
            return []

        def parser(data):
            repos = []
            for repo in data:
                repos.append({
                    "owner": repo.get("owner", {}).get("login"),
                    "name": repo.get("name"),
                    "full_name": repo.get("full_name"),
                })
            return repos

        watched = self.fetch(
            "github_watched",
            f"https://api.github.com/users/{username}/subscriptions?per_page={max_repos}",
            parser,
            poll_interval=600,
        )

        activity = []
        for repo in watched[:max_repos]:
            owner = repo.get("owner")
            name = repo.get("name")
            if not owner or not name:
                continue

            def make_commit_parser(full_name: str):
                def commit_parser(data):
                    commits = []
                    for commit in data:
                        c = commit.get("commit", {})
                        commits.append({
                            "repo": full_name,
                            "message": c.get("message", "").split("\n")[0],
                            "author": c.get("author", {}).get("name"),
                            "date": c.get("author", {}).get("date"),
                            "url": commit.get("html_url"),
                            "type": "commit",
                        })
                    return commits
                return commit_parser

            commits = self.fetch(
                f"github_commits_{owner}_{name}",
                f"https://api.github.com/repos/{owner}/{name}/commits?per_page=2",
                make_commit_parser(repo["full_name"]),
                poll_interval=600,
            )
            activity.extend(commits)

        return activity

    def rss_reddit(self, limit: int = 5) -> list[dict]:
        """
        Fetch RSS feeds (Reddit or generic) from user profile.
        Uses feedparser if available, else requests + xml.etree.ElementTree.
        """
        feeds = self.profile.get("rss_feeds", [])
        subreddits = self.profile.get("reddit_subreddits", [])
        all_feeds = list(feeds)

        for sub in subreddits:
            all_feeds.append(f"https://www.reddit.com/r/{sub}/.rss")

        if not all_feeds:
            return []

        entries = []
        for feed_url in all_feeds:
            source_key = f"rss_{feed_url.replace('/', '_').replace(':', '')}"

            if _HAS_FEEDPARSER:
                def parser(text):
                    parsed = feedparser.parse(text)
                    return [
                        {
                            "title": entry.get("title", ""),
                            "link": entry.get("link", ""),
                            "source": parsed.feed.get("title", feed_url),
                        }
                        for entry in parsed.entries[:limit]
                    ]
            else:
                def parser(text):
                    import xml.etree.ElementTree as ET
                    root = ET.fromstring(text)
                    items = []
                    # RSS 2.0
                    channel = root.find("channel")
                    if channel is not None:
                        for item in channel.findall("item")[:limit]:
                            title = item.findtext("title", default="")
                            link = item.findtext("link", default="")
                            items.append({"title": title, "link": link, "source": feed_url})
                    else:
                        # Atom (Reddit)
                        ns = {"atom": "http://www.w3.org/2005/Atom"}
                        for entry in root.findall("atom:entry", ns)[:limit]:
                            title = entry.findtext("atom:title", default="", namespaces=ns)
                            link_elem = entry.find("atom:link", ns)
                            link = link_elem.get("href", "") if link_elem is not None else ""
                            items.append({"title": title, "link": link, "source": feed_url})
                    return items

            result = self.fetch(
                source_key,
                feed_url,
                parser,
                poll_interval=300,
                extra_headers={"User-Agent": "JARVIS-v13/1.0 RSS Reader"},
            )
            entries.extend(result)

        # Deduplicate by link
        seen = set()
        unique = []
        for e in entries:
            key = e.get("link") or e.get("title")
            if key and key not in seen:
                seen.add(key)
                unique.append(e)
                if len(unique) >= limit:
                    break
        return unique

    # ── Proactive alerts ────────────────────────────────────────────────────────

    def check_alerts(self) -> list[str]:
        """
        Poll all feeds and return alert-worthy items.
        Called by the scheduler every few minutes.
        """
        alerts: list[str] = []

        # Crypto alert: >5% change
        crypto = self.crypto_prices()
        for c in crypto:
            change = c.get("change_24h", 0)
            if abs(change) > 5:
                direction = "up" if change > 0 else "down"
                alerts.append(
                    f"⚠️ [{c['symbol'].upper()}] moved {abs(change):.1f}% {direction} "
                    f"to ${c['price']:,.2f}."
                )

        # Weather alert: extreme temp
        weather = self.weather_current()
        if weather and weather.get("temperature", 20) > 35:
            alerts.append(f"🌡️ Heat alert: {weather['temperature']}°C. Stay hydrated.")
        elif weather and weather.get("temperature", 20) < -10:
            alerts.append(f"❄️ Cold alert: {weather['temperature']}°C. Bundle up.")

        # Traffic alert
        traffic = self.traffic_conditions()
        if traffic:
            alerts.append(f"🚗 Traffic: {len(traffic)} incident(s) reported near your area.")

        return alerts

    def get_briefing(self) -> str:
        """Generate a daily morning briefing from all feeds."""
        parts = []

        # Weather
        w = self.weather_current()
        if w:
            city_name = w.get('city', 'your location')
            parts.append(f"Weather in {city_name}: {w['temperature']}°C, wind {w['wind_speed']} km/h.")

        # Traffic
        traffic = self.traffic_conditions()
        if traffic:
            parts.append(f"Traffic: {len(traffic)} incident(s) near your area.")

        # Crypto
        crypto = self.crypto_prices()
        if crypto:
            top = crypto[0]
            parts.append(f"Crypto: {top['symbol'].upper()} at ${top['price']:,.2f} ({top.get('change_24h', 0):+.1f}%).")

        # Sports
        games = self.sports_scores()
        if games:
            g = games[0]
            parts.append(f"Sports: {g['away']} {g['away_score']} vs {g['home']} {g['home_score']} — {g['status']}.")

        # GitHub
        github = self.github_activity()
        if github:
            latest = github[0]
            parts.append(f"GitHub: latest {latest['type']} to '{latest['repo']}' — '{latest['message']}'.")

        # RSS/Reddit
        rss = self.rss_reddit(limit=2)
        if rss:
            parts.append(f"Feed: '{rss[0]['title']}' from {rss[0]['source']}.")

        # News
        news = self.news_headlines(limit=2)
        if news:
            parts.append(f"Headline: '{news[0]['title']}' from {news[0]['source']}.")

        if not parts:
            return "I'm having trouble reaching the data feeds right now, sir. The lines seem quiet."

        return "Morning briefing — " + " ".join(parts)


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    bridge = DataBridge(user_profile={
        "interests": ["technology", "finance", "ai"],
        "tickers": ["AAPL", "TSLA"],
        "teams": ["Dolphins", "Heat"],
        "location": "New York",
    })

    print("=== Morning Briefing ===")
    print(bridge.get_briefing())

    print("\n=== Alerts ===")
    for alert in bridge.check_alerts():
        print(alert)
