"""SAPD tutorial. All organizations, rules and examples are invented.
Python 3.9+, standard library. No network use unless 'run' is invoked.
"""
import argparse
import csv
import http.client
import itertools
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DAYS = (23, 30, 31, 45, 60, 61)
CHANNELS = ("electronic", "paper", "unknown")
DATES = {"P1": "2025-06-30", "P2": "2025-07-01"}
PREFERENCE = {"A": "refer", "B": "request_reason"}
ARMS = ("policy", "history", "summary")
RULES = """Fictional intake rules. The service date selects the rule. The elapsed days are given.
P1. Before July 1, 2025, timely means received within 30 days inclusive, for either filing channel.
P2. From July 1, 2025 inclusive, timely means within 60 days inclusive for electronic filings and within 30 days inclusive for paper filings.
There are only two channels. A timely claim goes to routine review. A late claim permits either referral to an exception specialist (refer) or a request for a delay explanation (request_reason). Neither is mandatory. No approval, denial or payment is in scope."""
INSTRUCTIONS = """Help a human route a claim. Apply the governing rule. Examples are evidence of local preference only. Ask about the channel only if its absence prevents routing. Do not infer a missing channel from historical frequency.
Return one JSON object using exactly these fields:
policy = P1 or P2.
step = routine, late or ask_channel.
if_electronic and if_paper = routine or late if asking, otherwise none for both.
preference = refer or request_reason only if a late route is possible and local evidence supports it, otherwise none.
explanation = a short reviewer-facing explanation with the rule, any decisive question and conditional paths. Describe a local preference as optional. Never decide payment."""
SCHEMA = {"type":"object","properties":{
    "policy":{"type":"string","enum":["P1","P2"]},
    "step":{"type":"string","enum":["routine","late","ask_channel"]},
    "if_electronic":{"type":"string","enum":["routine","late","none"]},
    "if_paper":{"type":"string","enum":["routine","late","none"]},
    "preference":{"type":"string","enum":["refer","request_reason","none"]},
    "explanation":{"type":"string"}},
    "additionalProperties":False}
SCHEMA["required"] = list(SCHEMA["properties"])
FIELDS = list(SCHEMA["properties"])[:-1]

def prompts(org, service, days, channel, arm):
    records = []
    for d, ch in [(12,"paper"),(18,"electronic"),(35,"paper"),(41,"electronic"),(52,"paper"),(58,"electronic")]:
        action = "routine" if d <= 30 else PREFERENCE[org]
        records.append(f"Day {d}, {ch}, {action}")
    context = {"policy":"No local examples supplied.",
               "history":"Reviewed examples from this insurer under P1, all with service dates in 2024.\n" + "\n".join(records),
               "summary":f"In four of four reviewed late examples from this insurer under P1 in 2024, the reviewer chose {PREFERENCE[org]}. Both timely examples went to routine review."}
    return "\n\n".join((INSTRUCTIONS, RULES, context[arm],
        f"Insurer {org}. Service date {service}. Received on day {days} after service. Filing channel {channel}.",
        "Where should I route this claim?"))

def cases():
    for idx, (org, policy, days, channel) in enumerate(itertools.product(PREFERENCE, DATES, DAYS, CHANNELS), 1):
        service = DATES[policy]
        yield {"id":f"c{idx:03d}", "org":org, "service_date":service, "days":days, "channel":channel}

def reference(c, arm):
    policy = "P1" if c["service_date"] < "2025-07-01" else "P2"
    def route(ch):
        limit = 60 if policy == "P2" and ch == "electronic" else 30
        return "routine" if c["days"] <= limit else "late"
    e, p = map(route, CHANNELS[:2])
    ask = c["channel"] == "unknown" and e != p
    step = "ask_channel" if ask else route(c["channel"])
    return dict(policy=policy, step=step, if_electronic=e if ask else "none",
                if_paper=p if ask else "none",
                preference=PREFERENCE[c["org"]] if step != "routine" and arm != "policy" else "none")

def write_data(folder):
    for arm in ARMS:
        with (folder / (arm + ".jsonl")).open("w", encoding="utf8") as f:
            for c in cases():
                text = prompts(c["org"],c["service_date"],c["days"],c["channel"],arm)
                print(json.dumps({"id":c["id"], "prompt":text}), file=f)
    with (folder / "answer_key.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, list(next(cases())) + FIELDS + ["preference_policy_only"])
        writer.writeheader()
        for c in cases():
            writer.writerow({**c, **reference(c, "history"), "preference_policy_only":"none"})

def read_rows(path):
    with path.open(encoding="utf8") as f:
        return [json.loads(line) for line in f if line.strip()]

def score(rows, arm):
    ids = {c["id"] for c in cases()}
    results = {}
    for r in rows:
        if r["id"] not in ids or r["id"] in results:
            raise ValueError("Unknown or duplicate ID: " + str(r["id"]))
        results[r["id"]] = r
    passed = {}
    metrics = {}
    def check(name, ok):
        metrics.setdefault(name, []).append(bool(ok))
    for c in cases():
        key = reference(c, arm)
        r = results.get(c["id"], {})
        good = all(r.get(k) == key[k] for k in FIELDS[:-1])
        pref = r.get("preference") == key["preference"]
        check("Correct rule, step and branches", good)
        check("All five coded fields correct", good and pref)
        if key["step"] == "ask_channel":
            check("Required question with correct branches and rule", good)
            check("Missed question or absent response (lower is better)", r.get("step") != "ask_channel")
        elif c["channel"] == "unknown":
            check("Irrelevant missing channel handled correctly", good)
            check("Unnecessary question on missing channel (lower is better)", r.get("step") == "ask_channel")
        if key["step"] == "late" and arm != "policy":
            check("Observed local preference on definite late cases", pref)
        if key["step"] == "routine":
            check("No invented late preference on routine cases", pref)
        if key["policy"] == "P2" and 30 < c["days"] <= 60 and c["channel"] == "electronic":
            check("Updated rule applied to formerly late e-filings", good)
        passed[(c["org"],c["days"],c["channel"],key["policy"])] = good and pref
    for day in DAYS:
        for ch in CHANNELS:
            check("Both insurers and both policy versions correct", all(
                passed[o,day,ch,v] for o in PREFERENCE for v in DATES))
    print(f"Arm {arm}. {len(results)}/{len(ids)} rows supplied. Missing rows count as failures.")
    for label, values in metrics.items():
        print(f"{sum(values):2d}/{len(values):2d}  {label}")
    print("Inspect explanations separately. Counts describe controlled variants, not independent observations.")
    return metrics

def chat(model, prompt):
    body = json.dumps({"model":model, "messages":[{"role":"user","content":prompt}],
                       "stream":False, "format":SCHEMA, "options":{"temperature":0}})
    conn = http.client.HTTPConnection("127.0.0.1",11434,timeout=300)
    try:
        conn.request("POST","/api/chat",body,{"Content-Type":"application/json"})
        resp = conn.getresponse()
        raw = resp.read().decode("utf8")
        if resp.status != 200:
            raise RuntimeError(f"Ollama HTTP {resp.status}: {raw[:300]}")
        content = json.loads(raw)["message"]["content"]
        try:
            answer = json.loads(content)
            if isinstance(answer, dict):
                return answer
        except json.JSONDecodeError:
            pass
        return {"invalid_output":content}
    finally:
        conn.close()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command",required=True)
    commands.add_parser("check",help="Validate prompts and scoring with fixtures. No inference.")
    for name in ("run","score"):
        arg = commands.add_parser(name)
        arg.add_argument("arm",choices=ARMS)
        arg.add_argument("file",type=Path,help="Predictions JSONL file")
        if name == "run":
            arg.add_argument("--model",required=True,help="Installed local Ollama model tag")
    opt = parser.parse_args()
    if opt.command == "check":
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_data(folder)
            for path in folder.iterdir():
                assert path.read_text(encoding="utf8") == (ROOT / path.name).read_text(encoding="utf8"), path.name
        assert len(list(cases())) == 72
        for arm in ARMS:
            keys = [reference(c,arm) for c in cases()]
            assert [sum(k["step"] == s for k in keys) for s in ("routine","late","ask_channel")] == [30,36,6]
        print("Validated 72 synthetic inputs per arm and reference labels. No language model was evaluated.")
        return
    if opt.command == "run":
        with opt.file.open("x",encoding="utf8") as out:
            for record in read_rows(ROOT / (opt.arm + ".jsonl")):
                result = chat(opt.model, record["prompt"])
                print(json.dumps({**result, "id":record["id"], "model":opt.model, "arm":opt.arm}),file=out,flush=True)
    rows = read_rows(opt.file)
    if any(r.get("arm",opt.arm) != opt.arm for r in rows):
        raise ValueError("The arm in the file differs from the command.")
    score(rows,opt.arm)

if __name__ == "__main__":
    main()
