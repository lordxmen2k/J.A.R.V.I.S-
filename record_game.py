import json
from pathlib import Path
from datetime import datetime

stats_file = Path('hobbies/relax_display/chessmate_data/chessmate_stats.json')
stats = json.load(open(stats_file))

stats['total_games'] += 1
stats['losses'] += 1
stats['as_black']['games'] += 1
stats['as_black']['losses'] += 1
stats['last_updated'] = datetime.now().isoformat()

json.dump(stats, open(stats_file, 'w'))
print('=== STATS ===')
print(f"Games: {stats['total_games']}, Wins: {stats['wins']}, Losses: {stats['losses']}, Draws: {stats['draws']}")
print(f"As Black: {stats['as_black']}")
print(f"As White: {stats['as_white']}")

games_file = Path('hobbies/relax_display/chessmate_data/chessmate_games.jsonl')
with open(games_file, 'a') as f:
    game = {
        'result': '1-0',
        'jarvis_color': 'black',
        'moves': 89,
        'timestamp': datetime.now().isoformat()
    }
    f.write(json.dumps(game) + '\n')
print('Game logged.')
