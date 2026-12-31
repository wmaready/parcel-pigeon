"""One-off, deterministic clean-up of data/news.json (December 2026): stories that report one event, which the automatic
duplicate check did not catch, become one story with every source listed. No model calls; running it again changes nothing.

  python3 tools/merge_stories.py          # writes data/news.json, retracted.json, threads.json, events.json, deals.json
  python3 tools/merge_stories.py --dry    # prints what it would do

Each group is [the story that stays, the stories that fold into it]. The staying story keeps its text; it gains the other
stories' sources. Storylines, same-week links and M&A cards that named a folded story follow the story that stays."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from common import load, save, canon, remap_story_ids   # noqa: E402

PLAN = [
    ("a2e957b979df2", ["a664cade13418"], "USPS confirms the cyber incident"),
    ("a27558f8120f1", ["aa59a598b4fed"], "USPS's first two months of FY2027, one release"),
    ("wee0305505f86", ["w1f4f3e2375db"], "FedEx G20 Miami service alert and its ZIP list"),
    ("a2743c3e61f19", ["a0f57121b1b55", "a2a23a4b29a72"], "NYC Council passes the Delivery Protection Act"),
    ("wdb965f43806e", ["w99f91fe3bb4a"], "USPS Price List Notice 123"),
    ("a318dc3f022f7", ["ae64a0aa88828"], "InPost acquisition completes"),
    ("a9af248934543", ["a9df3edf051f4"], "Democrats question DoorDash on Instacart"),
    ("w7239b853b403", ["w2b3bc87cf38d"], "FedEx international Demand Surcharge start date"),
    ("w6dfc88b674f4", ["w3457e5e0d574"], "OnTrac fuel surcharge table effective Jan 16, 2027"),
]


def run(live, plan=PLAN):
    by = {s["id"]: s for s in live}
    twin_of, log = {}, []
    for keep, gone, why in plan:
        if keep not in by:
            continue
        k = by[keep]
        have = {canon(x.get("url") or "") for x in k.get("srcs") or []}
        for g in gone:
            if g not in by:
                continue
            for x in by[g].get("srcs") or []:
                if canon(x.get("url") or "") not in have:
                    k.setdefault("srcs", []).append(x); have.add(canon(x.get("url") or ""))
            twin_of[g] = keep
            log.append({"id": g, "why": f"Same event as {keep}: {k.get('title')}"})
    return [s for s in live if s["id"] not in twin_of], twin_of, log


if __name__ == "__main__":
    live = load("news.json", [])
    out, twin_of, log = run(live)
    print(f"{len(twin_of)} stories fold into another" if twin_of else "nothing to merge")
    for g in log:
        print(" ", g["id"], "->", g["why"][:90])
    if twin_of and "--dry" not in sys.argv:
        gone = load("retracted.json", [])
        known = {x.get("id") for x in gone}
        save("retracted.json", gone + [g for g in log if g["id"] not in known])
        remap_story_ids(twin_of)
        dl, moved = load("deals.json", []), False
        for d in dl:
            if d.get("story") in twin_of:
                d["story"] = twin_of[d["story"]]; moved = True
            for u in d.get("updates") or []:
                if isinstance(u, dict) and u.get("story") in twin_of:
                    u["story"] = twin_of[u["story"]]; moved = True
        if moved:
            save("deals.json", dl)
        save("news.json", out)
