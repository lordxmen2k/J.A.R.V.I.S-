from pathlib import Path
p = Path('modules/jarvis_relax_mode.py')
content = p.read_bytes().decode('utf-8', errors='replace')

# 1. Add auto_started flag
old1 = '        game_over_handled = False\n        moves_made = 0'
new1 = '        game_over_handled = False\n        auto_started = False      # True for auto-restarted games (not recorded)\n        moves_made = 0'
content = content.replace(old1, new1)

# 2. Skip recording for auto-started games
old2 = '''                        # Learn from the game
                        if engine:
                            try:
                                result_clean = "1-0" if "JARVIS wins" in result else "0-1" if "Stockfish wins" in result else "Â½-Â½"
                                engine.learn_from_game(move_history, result_clean, jarvis_color)
                            except Exception as learn_err:
                                print(f"  [Relax] learn_from_game error: {learn_err}", flush=True)'''

new2 = '''                        # Learn from the game (skip auto-restarted games)
                        if engine and not auto_started:
                            try:
                                result_clean = "1-0" if "JARVIS wins" in result else "0-1" if "Stockfish wins" in result else "1/2-1/2"
                                engine.learn_from_game(move_history, result_clean, jarvis_color)
                            except Exception as learn_err:
                                print(f"  [Relax] learn_from_game error: {learn_err}", flush=True)
                        elif auto_started:
                            print("  [Relax] Auto-started game -- not recording stats.", flush=True)'''

content = content.replace(old2, new2)

# 3. Mark auto_started when restart happens
old3 = '''                        if not self._stop_event.is_set():
                            try:
                                next_file.write_text("restart", encoding="utf-8")
                                print("  [Relax] Auto-restarting game...", flush=True)
                            except Exception:
                                pass
                        continue'''

new3 = '''                        if not self._stop_event.is_set():
                            try:
                                next_file.write_text("restart", encoding="utf-8")
                                auto_started = True
                                print("  [Relax] Auto-restarting game...", flush=True)
                            except Exception:
                                pass
                        continue'''

content = content.replace(old3, new3)

p.write_bytes(content.encode('utf-8'))
print('Auto-start recording fix applied.')
