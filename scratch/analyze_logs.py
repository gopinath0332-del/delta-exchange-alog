import glob
import os
import re
from collections import defaultdict

log_files = sorted(glob.glob('logs/trading.log*'))
print(f"Found {len(log_files)} log files: {log_files}")

error_categories = defaultdict(lambda: {"count": 0, "files": set(), "examples": []})
warning_categories = defaultdict(lambda: {"count": 0, "files": set(), "examples": []})

level_re = re.compile(r'\[(ERROR|CRITICAL)\s*\]|\blevel=(ERROR|CRITICAL)\b|\[(error|critical)\s*\]')
warn_re = re.compile(r'\[WARNING\s*\]|\blevel=WARNING\b|\[warning\s*\]')

for fpath in log_files:
    fname = os.path.basename(fpath)
    try:
        with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if level_re.search(line):
                    # Classify error
                    line_clean = line.strip()
                    cat = "Other Error"
                    if "only_reduce_only_orders_allowed" in line:
                        cat = "Reduce Only Orders (NVDAX / Delisted)"
                    elif "Rate limit" in line or "rate_limit" in line or "429" in line:
                        cat = "Rate Limiting (429)"
                    elif "Firestore service account file not found" in line:
                        cat = "Firestore Service Account Missing"
                    elif "Failed to fetch real position after order" in line:
                        cat = "Post-Order Position Fetch Failure"
                    elif "Time drift detected" in line or "expired_signature" in line:
                        cat = "Time Drift / Expired Signature"
                    elif "Connection reset" in line or "timeout" in line.lower() or "connection error" in line.lower():
                        cat = "Network / Connection Timeout"
                    elif "Failed to place order" in line or "Order failed" in line:
                        cat = "Order Placement Failure"
                    elif "Stop-Loss Failed" in line or "bracket" in line.lower():
                        cat = "Stop Loss / Bracket Order Failure"
                    elif "Reconciliation" in line or "reconcile" in line.lower():
                        cat = "Reconciliation Failure"
                    elif "Discord" in line:
                        cat = "Discord Notification Error"
                    elif "HTTP Error" in line or "API request failed" in line:
                        cat = "General API / HTTP Error"
                    elif "Traceback" in line or "Exception" in line:
                        cat = "Python Traceback / Unhandled Exception"

                    error_categories[cat]["count"] += 1
                    error_categories[cat]["files"].add(fname)
                    if len(error_categories[cat]["examples"]) < 3:
                        error_categories[cat]["examples"].append(line_clean[:220])

                elif warn_re.search(line):
                    line_clean = line.strip()
                    cat = "Other Warning"
                    if "Time drift detected" in line:
                        cat = "Time Drift Clock Offset Sync"
                    elif "rate limit" in line.lower():
                        cat = "Rate Limit Warning"
                    elif "Failed to fetch real position" in line:
                        cat = "Post-Order Position Fetch Warning"
                    elif "No candle data" in line:
                        cat = "No Candle Data Warning"
                    elif "timed out" in line.lower() or "timeout" in line.lower():
                        cat = "Timeout / Retry Warning"
                    elif "Firestore" in line:
                        cat = "Firestore Warning"
                    elif "Discord" in line:
                        cat = "Discord Warning"

                    warning_categories[cat]["count"] += 1
                    warning_categories[cat]["files"].add(fname)
                    if len(warning_categories[cat]["examples"]) < 2:
                        warning_categories[cat]["examples"].append(line_clean[:220])
    except Exception as e:
        print(f"Error reading {fpath}: {e}")

print("\n" + "=" * 70)
print("ERROR SCENARIOS SUMMARY")
print("=" * 70)
for cat, data in sorted(error_categories.items(), key=lambda x: x[1]["count"], reverse=True):
    print(f"\n🔴 [{data['count']} occurrences] {cat}")
    print(f"   Files: {sorted(list(data['files']))}")
    for ex in data["examples"]:
        print(f"   Sample: {ex}")

print("\n" + "=" * 70)
print("WARNING SCENARIOS SUMMARY")
print("=" * 70)
for cat, data in sorted(warning_categories.items(), key=lambda x: x[1]["count"], reverse=True):
    print(f"\n🟡 [{data['count']} occurrences] {cat}")
    print(f"   Files: {sorted(list(data['files']))}")
    for ex in data["examples"]:
        print(f"   Sample: {ex}")
