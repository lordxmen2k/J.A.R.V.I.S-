#!/usr/bin/env python
"""
Direct Playwright diagnostic for Flappy Bird.
Wraps playerJump, counts frames, logs death data to console.
"""
import time
from http.server import HTTPServer, SimpleHTTPRequestHandler
import threading, os

os.chdir(r'G:\Python Projects\J.A.R.V.I.S\hobbies')
server = HTTPServer(('127.0.0.1', 0), SimpleHTTPRequestHandler)
port = server.server_address[1]
t = threading.Thread(target=server.serve_forever, daemon=True)
t.start()

from modules.jarvis_relax_game_runner import _HOOKS, GameMemory, _DECIDERS
from playwright.sync_api import sync_playwright

pw = sync_playwright().start()
browser = pw.chromium.launch(headless=False)
ctx = browser.new_context(viewport={'width': 400, 'height': 600})
page = ctx.new_page()

# Listen to JS console
page.on("console", lambda msg: print(f"[JS CONSOLE] {msg.text}"))

page.goto(f'http://127.0.0.1:{port}/games/flappybird/index.html')
time.sleep(2.5)

# Mute audio
page.evaluate("() => { try { if (typeof buzz !== 'undefined' && buzz.all) buzz.all().mute(); } catch(e) {} }")

# Inject AI hook
page.evaluate(_HOOKS['flappybird'])

# Inject frame counter + death monitor
page.evaluate("""() => {
    window._frameCount = 0;
    window._jumpCount = 0;
    const orig = playerJump;
    playerJump = function() { window._jumpCount++; orig(); };
    
    setInterval(() => {
        if (currentstate === 2 && !window._deathLogged) {
            window._deathLogged = true;
            console.log('DEATH at frame', window._frameCount, 
                        'jumps:', window._jumpCount,
                        'pos:', position, 'vel:', velocity,
                        'gapTop:', (window._aiState || {}).gapTop,
                        'gapBottom:', (window._aiState || {}).gapBottom);
        }
        window._frameCount++;
    }, 16);
}""")

time.sleep(0.5)

memory = GameMemory()
decider = _DECIDERS['flappybird']

print("=" * 60)
print("Starting 40 ticks of Flappy Bird AI diagnostic")
print("=" * 60)

for i in range(40):
    time.sleep(0.05)
    state = page.evaluate('() => window._aiState || {}')
    memory.push(state)
    action = decider(state, memory)
    if action:
        page.evaluate("() => { window._aiDecision = '%s'; }" % action)
    print(f"tick {i:2d}: state={state.get('state')}, pos={state.get('pos'):6.1f}, "
          f"vel={state.get('vel'):5.2f}, action={action!r:8s}, "
          f"pipeDist={state.get('pipeDist'):5.0f}, gapCenter={state.get('gapCenter'):6.1f}, "
          f"jumps={state.get('hookJumps', 0)}")
    if state.get('state') == 2:
        print("GAME OVER detected")
        time.sleep(0.5)  # Let console log flush
        break

print("=" * 60)
print("Done — closing browser")
print("=" * 60)

ctx.close()
browser.close()
pw.stop()
server.shutdown()
