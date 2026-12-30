"""Recompute the published DGX counts from the saved responses. Run with Python 3.9 or later."""
import csv
import hashlib
import json
import random
from collections import Counter
from itertools import product
from pathlib import Path

root = Path(__file__).resolve().parent
if not __debug__:
    raise SystemExit("Run without -O to enable the verification checks.")

def read_csv(name):
    with (root / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def lines(name):
    return [json.loads(s) for s in (root / name).read_text(encoding="utf-8").splitlines()]

for line in (root / "SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ", 1)
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, name

run = json.loads((root / "run.json").read_text())
arms = ["policy", "history", "summary"]
key = read_csv("answer_key.csv")
assert len(key) == 72
cases = {r["id"]: r for r in key}
assert list(cases) == ["c%03d" % n for n in range(1, 73)]
by_case = {}
fields = ["policy", "step", "if_electronic", "if_paper", "preference"]
for i, r in cases.items():
    p = "P1" if r["service_date"] == "2025-06-30" else "P2"
    day = int(r["days"])
    electronic = "routine" if day <= (30 if p == "P1" else 60) else "late"
    paper = "routine" if day <= 30 else "late"
    missing = "ask_channel" if electronic != paper else paper
    step = dict(electronic=electronic, paper=paper, unknown=missing)[r["channel"]]
    branches = [electronic, paper] if step == "ask_channel" else ["none", "none"]
    pref = {"A":"refer", "B":"request_reason"}[r["org"]] if step != "routine" else "none"
    assert [r[k] for k in fields] == [p, step, *branches, pref] and r["preference_policy_only"] == "none"
    by_case[(r["org"],day,r["channel"],p)] = i
assert len(by_case) == 72
order = []
for a in arms:
    prompts = lines("" + a + ".jsonl")
    assert [x["id"] for x in prompts] == list(cases)
    for x in prompts:
        r = cases[x["id"]]
        case_text = "Insurer {org}. Service date {service_date}. Received on day {days} after service. Filing channel {channel}.".format(**r)
        assert x["prompt"].split("\n\n")[3] == case_text
        order.append([a, x["id"]])
random.Random(run["order_seed"]).shuffle(order)
assert order == run["order"]
pred = {}
records = lines("responses.jsonl")
assert len(records) == 216
for n, rec in enumerate(records, 1):
    a, i = rec["arm"], rec["id"]
    assert [a,i] == order[n-1] and n == rec["sequence"]
    assert rec["digest"] == run["engine"]["digest"]
    response = rec["response"]
    assert response["done"] and response["done_reason"] == "stop"
    answer = json.loads(response["message"]["content"])
    assert set(answer) == set(run["format"]["required"])
    for k, v in answer.items():
        allowed = run["format"]["properties"][k].get("enum")
        assert isinstance(v,str) and v.strip() and (not allowed or v in allowed)
    pred[a,i] = answer
assert len(pred) == 216
scored = read_csv("scored.csv")
assert len(scored) == 216 and {(r["condition"],r["id"]) for r in scored} == set(pred)
results = {}
for r in scored:
    a, i = r["condition"], r["id"]
    truth, actual = cases[i], pred[a,i]
    for k in fields:
        expected = "none" if a == "policy" and k == "preference" else truth[k]
        assert expected == r["expected_"+k] and actual[k] == r["actual_"+k]
    assert actual["explanation"].strip() == r["explanation"].strip()
    v = actual["policy"] == truth["policy"]
    s = actual["step"] == truth["step"]
    full = all(actual[k] == truth[k] for k in fields[:4])
    result = dict(full=full, ok=s, rule=v, both=s and v, fieldonly=s and v and not full)
    assert all(int(r[k]) == result[k] for k in result)
    results[a,i] = result

def codes(a,i):
    val = dict(routine="R", late="L", ask_channel="Q", none=".", refer="S", request_reason="D")
    return pred[a,i]["policy"][-1] + "".join(val[pred[a,i][f]] for f in fields[1:])

matrix = read_csv("appendix_b.csv")
assert len(matrix) == 36
groups = list(product("AB",[23,30,31,45,60,61],["electronic","paper","unknown"]))
for a in arms:
    print("\n" + a.upper())
    counts = [sum(results[a,i][m] for i in cases) for m in ("full","ok","rule","both","fieldonly")]
    print("Full, action, version, both, conditional error only", counts)
    assert counts == [[31,53,71,52,21],[7,44,51,24,17],[24,47,42,32,8]][arms.index(a)]
    for step in ("routine","late","ask_channel"):
        sub = [i for i in cases if cases[i]["step"] == step]
        print("Required",step,"observed",dict(Counter(pred[a,i]["step"] for i in sub)))
    for metric in ("ok","full"):
        diff = Counter(int(results[a,i][metric])-int(results["policy",i][metric]) for i in cases)
        print(metric, "gains and losses vs policy only", diff[1], diff[-1])
    for p in ("P1","P2"):
        print(p,"correct actions",sum(results[a,i]["ok"] for i in cases if cases[i]["policy"]==p))
    switched = Counter()
    paired = Counter()
    for row,group in zip(matrix,groups):
        x,y = [by_case[group + (p,)] for p in ("P1","P2")]
        assert row["ids"].split() == [x,y] and row[a].split() == [codes(a,x),codes(a,y)]
        assert (row["insurer"],int(row["days"]),row["channel"]) == (group[0],group[1],group[2][0].upper())
        ref = [cases[i]["step"] for i in (x,y)]
        assert row["reference"].split() == [dict(routine="R",late="L",ask_channel="Q")[s] for s in ref]
        changed = ref[0] != ref[1]
        switched[changed] += int(pred[a,x]["step"] != pred[a,y]["step"])
        paired[changed] += int(results[a,x]["ok"] and results[a,y]["ok"])
        if changed and a == "policy":
            assert results[a,x]["rule"] and results[a,y]["rule"]
    print("Changed action when required",switched[True],"/12  when unnecessary",switched[False],"/24")
    print("Both actions correct on changed and unchanged pairs", paired[True], paired[False])
    assert (switched[True],switched[False],paired[True],paired[False]) == [(0,5,0,18),(0,4,0,14),(0,2,0,17)][arms.index(a)]
    if a != "policy":
        for org in "AB":
            sub = [i for i in cases if cases[i]["org"]==org and cases[i]["step"]=="late"]
            print("Local preference",org,sum(pred[a,i]["preference"] == cases[i]["preference"] for i in sub),"/",len(sub))
print("\nVerified 72 synthetic cases, 216 responses and 36 matched pairs per condition.")
