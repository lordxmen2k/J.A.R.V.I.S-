# -*- coding: utf-8 -*-
"""
One-time Lichess Bot Account Upgrader
═══════════════════════════════════════════════════════════════════════════════
Run this once to upgrade your Lichess account to a BOT account.
After it succeeds, you never need to run it again.

Usage:  python _upgrade_lichess_bot.py
"""

import json
import sys
import time
from pathlib import Path

try:
    import requests
except ImportError:
    print("'requests' not installed — run: pip install requests")
    sys.exit(1)

CONFIG = Path("hobbies/human_chess/human_chess_config.json")
LICHESS_BASE = "https://lichess.org"

if not CONFIG.exists():
    print(f"Config not found: {CONFIG}")
    sys.exit(1)

cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
token = cfg.get("lichess_token", "").strip()

if not token or token == "YOUR_LICHESS_API_TOKEN_HERE":
    print("No API token set. Add your token to:")
    print(f"  {CONFIG}")
    print("  under 'lichess_token'")
    sys.exit(1)

headers = {"Authorization": f"Bearer {token}"}

# Check current status
me = requests.get(f"{LICHESS_BASE}/api/account", headers=headers).json()
user_id = me.get("id", "")
if not user_id:
    print("Could not authenticate. Check your token.")
    sys.exit(1)

if me.get("title") == "BOT":
    print(f"✅ Account '{user_id}' is already a BOT. Nothing to do.")
    sys.exit(0)

print(f"Account '{user_id}' is not a BOT. Upgrading now...")
upgrade = requests.post(f"{LICHESS_BASE}/api/bot/account/upgrade", headers=headers)

if upgrade.ok:
    print("✅ Upgrade accepted! Waiting for Lichess to process...")
    time.sleep(2)
    me = requests.get(f"{LICHESS_BASE}/api/account", headers=headers).json()
    if me.get("title") == "BOT":
        print(f"✅ Confirmed! Account '{user_id}' is now a BOT.")
        print("⚠️  WARNING: This account can NEVER play as a human again.")
        print("   Use a dedicated account for JARVIS, not your personal one.")
        print("\n🎮 You can now say 'Play human chess' to start.")
    else:
        print("⚠️  Upgrade reported OK but title still not BOT.")
        print("   Wait a minute and run this script again.")
else:
    print(f"❌ Upgrade failed: {upgrade.status_code} {upgrade.text}")
    print("\nYou can upgrade manually via curl:")
    print(f"  curl -X POST https://lichess.org/api/bot/account/upgrade \\")
    print(f'    -H "Authorization: Bearer {token}"')
