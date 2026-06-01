import difflib, sys
sys.stdout.reconfigure(encoding='utf-8')
with open('jarvis_ghost_chat_v9.py', 'r', encoding='utf-8') as f:
    v9 = f.readlines()
with open('jarvis_ghost_chat_v10.py', 'r', encoding='utf-8') as f:
    v10 = f.readlines()
diff = list(difflib.unified_diff(v9, v10, lineterm=''))
with open('diff_output.txt', 'w', encoding='utf-8') as out:
    for line in diff:
        out.write(line + '\n')
print(f"Wrote {len(diff)} diff lines to diff_output.txt")
