import sys
sys.path.insert(0, r"G:\Python Projects\J.A.R.V.I.S")
from modules.jarvis_camera_dashboard import _title_matches_location, CameraDashboard

# Relevance checks
print("Miami in title:", _title_matches_location("Miami Live Webcam", "Miami"))
print("Rome in Ethiopia:", _title_matches_location("Rome Italy Live", "Ethiopia"))
print("NYC in New York:", _title_matches_location("Times Square NYC", "New York"))

# Cascade test
d = CameraDashboard()
results, tried, source = d._cascade_search("Ethiopia")
print(f"Ethiopia: {len(results)} results, tried={tried}, source={source}")
for r in results:
    print(f"  - {r['name']}")

results2, tried2, source2 = d._cascade_search("Florida")
print(f"Florida: {len(results2)} results, tried={tried2}, source={source2}")
for r in results2:
    print(f"  - {r['name']}")
