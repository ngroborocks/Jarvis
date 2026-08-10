"""Dev-only smoke for the Phase 7 briefing. Run: python -m copilot._briefing_smoke"""

from copilot import briefing, sources

data = sources.collect_all()
for name, d in data.items():
    print(f"{name:10} connected={str(d['connected']):5} {d['summary'][:70]}")
print()
print("BRIEFING:", briefing.briefing(polish=False)[:400])
print()
print("parse 07:30 ->", briefing._parse_hhmm("07:30"),
      "| bad ->", briefing._parse_hhmm("x"))
