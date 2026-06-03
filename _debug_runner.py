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
page.goto(f'http://127.0.0.1:{port}/games/flappybird/index.html')
time.sleep(2.5)

page.evaluate("""() => { try { if (typeof buzz !== 'undefined' && buzz.all) buzz.all().mute(); } catch(e) {} }""")
page.evaluate(_HOOKS['flappybird'])
time.sleep(0.5)

memory = GameMemory()
decider = _DECIDERS['flappybird']

for i in range(40):
    time.sleep(0.05)
    state = page.evaluate('() => window._aiState || {}')
    memory.push(state)
    action = decider(state, memory)
    if action:
        page.evaluate("() => { window._aiDecision = '%s'; }" % action)
    print(f"tick {i}: state={state.get('state')}, pos={state.get('pos'):.1f}, vel={state.get('vel'):.2f}, action={action!r}, pipeDist={state.get('pipeDist'):.1f}, gapCenter={state.get('gapCenter'):.1f}")
    if state.get('state') == 2:
        print("GAME OVER")
        break

ctx.close()
browser.close()
pw.stop()
server.shutdown()
print("Done")
