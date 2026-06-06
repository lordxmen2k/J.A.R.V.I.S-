from modules.jarvis_chessmate_engine_v13 import ChessmateEngine
from pathlib import Path
import time, chess

def benchmark(engine, fen):
    board = chess.Board(fen)
    in_book = engine._check_opening_book(board) is not None
    if in_book:
        return 0.00, 'book', 0, False
    start = time.time()
    san, thought = engine.decide_move(fen)
    elapsed = time.time() - start
    over_limit = elapsed > 12
    return elapsed, san, engine.nodes_searched, over_limit

tests = [
    ('rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1', 'Start'),
    ('r1bq1rk1/pp2ppbp/2np1np1/8/3NP3/2N1BP2/PPPQ2PP/R3KB1R b KQ - 0 1', 'Tactical'),
    ('rnbqkb1r/ppp2ppp/4pn2/3p4/2PP4/4PN2/PP3PPP/RNBQKB1R w KQkq - 0 1', 'Middlegame'),
    ('r4rk1/ppp2ppp/2np1n2/1B2p3/1b2P3/2NP1N2/PPP2PPP/R4RK1 w - - 0 1', 'Balanced'),
    ('8/8/8/4k3/8/8/4K3/4R3 w - - 0 1', 'Endgame'),
]

print('Testing depth 3...')
engine3 = ChessmateEngine(Path('hobbies/relax_display/chessmate_data'), search_depth=3)
results3 = []
for fen, label in tests:
    t, m, n, over = benchmark(engine3, fen)
    results3.append((label, t, m, n, over))

print('Testing depth 4...')
engine4 = ChessmateEngine(Path('hobbies/relax_display/chessmate_data'), search_depth=4)
results4 = []
for fen, label in tests:
    t, m, n, over = benchmark(engine4, fen)
    results4.append((label, t, m, n, over))

print()
print('=' * 90)
print('BENCHMARK: Depth 3 vs Depth 4 (Hand-Crafted Eval)')
print('Positions > 12s marked with *** DISCARDED ***')
print('=' * 90)
print('%-15s %-12s %-12s %-8s %-10s %-10s' % ('Position', 'Depth 3', 'Depth 4', 'Ratio', 'D3 Move', 'D4 Move'))
print('-' * 90)

total3 = 0
total4 = 0
valid_count = 0
for (label, t3, m3, n3, o3), (label2, t4, m4, n4, o4) in zip(results3, results4):
    discard = o3 or o4
    if discard:
        print('%-15s %6.2fs     %6.2fs     *** DISCARDED (>12s) ***' % (label, t3, t4))
    else:
        total3 += t3
        total4 += t4
        valid_count += 1
        ratio = t4 / t3 if t3 > 0 else 0
        print('%-15s %6.2fs     %6.2fs     %5.1fx    %-10s %-10s' % (label, t3, t4, ratio, m3, m4))

print('-' * 90)
if valid_count > 0:
    print('%-15s %6.2fs     %6.2fs     %5.1fx' % ('AVERAGE', total3/valid_count, total4/valid_count, total4/total3))
else:
    print('No valid positions (all > 12s)')
print('=' * 90)
