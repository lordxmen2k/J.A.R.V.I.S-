from pathlib import Path
p = Path('modules/jarvis_chessmate_engine_v13.py')
content = p.read_bytes().decode('utf-8', errors='replace')

start_marker = '    def _adjust_depth(self, jarvis_color):'
end_marker = '    def _detect_blunders(self, move_history, jarvis_color):'

start_idx = content.find(start_marker)
end_idx = content.find(end_marker)

if start_idx != -1 and end_idx != -1:
    new_func = '    def _adjust_depth(self, jarvis_color):\n        # Depth fixed for consistency - adaptive adjustment disabled\n        pass\n\n'
    content = content[:start_idx] + new_func + content[end_idx:]
    p.write_bytes(content.encode('utf-8'))
    print('Fixed _adjust_depth: adaptive depth disabled')
else:
    print('Could not find markers')
