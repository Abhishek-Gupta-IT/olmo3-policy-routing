"""Offline scoring and paired comparisons for the SAPD Mac pilot."""
import csv
import html
import json
from itertools import combinations
import pilot

ARMS=pilot.ARMS
CASES=list(pilot.cases())

def parse(record):
    response=record["response"]
    if response.get("done_reason")=="length":
        return {}, "token limit"
    try:
        row=json.loads(response["message"]["content"])
    except (ValueError,TypeError,KeyError):
        return {}, "invalid JSON"
    if not isinstance(row,dict) or set(row)!=set(pilot.SCHEMA["required"]):
        return {}, "incorrect field set"
    for k,definition in pilot.SCHEMA["properties"].items():
        if not isinstance(row[k],str) or not row[k].strip() or ("enum" in definition and row[k] not in definition["enum"]):
            return {}, "invalid "+k
    return row,""

def csv_out(path,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            # CSV is for spreadsheet review. Preserve unaltered text in the raw JSON.
            writer.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v)
                             for k,v in row.items()})

def signed(n):
    return f"{n:+.1f}"

def render(folder,manifest,raw):
    outputs=[]
    def path(name):
        outputs.append(folder/name)
        return outputs[-1]
    reviews=[]
    success={}
    metrics={}
    for a in ARMS:
        results=[]
        with path(a+".jsonl").open("w",encoding="utf-8") as f:
            for case in CASES:
                i=case["id"]
                pred,issue=parse(raw[a,i])
                key=pilot.reference(case,a)
                correct=all(pred.get(k)==key[k] for k in pilot.FIELDS[:-1])
                success[a,i]=correct
                results.append({**pred,"id":i,"model":manifest["engine"]["model"],"arm":a,"error":issue})
                print(json.dumps(results[-1],ensure_ascii=False),file=f)
                reviews.append({**case,"condition":a,"route_correct":int(correct),
                    "preference_correct":int(pred.get("preference")==key["preference"]),
                    "output_error":issue,**{"expected_"+k:v for k,v in key.items()},
                    **{"actual_"+k:pred.get(k,"") for k in pilot.FIELDS},
                    "explanation":pred.get("explanation",""),"manual_notes":""})
        metrics[a]=pilot.score(results,a)
        metrics[a]["Invalid or truncated outputs (lower is better)"]=[bool(v["error"]) for v in results]
        if a=="policy":
            metrics[a]["Unsupported preference, no history (lower is better)"]=[
                not v["error"] and v["preference"]!="none" for v in results]
    names=list(dict.fromkeys(label for a in ARMS for label in metrics[a]))
    def counts(a,label):
        vals=metrics[a].get(label,[])
        if not vals:
            return ("","","")
        return (sum(vals),len(vals),round(100*sum(vals)/len(vals),1))
    scores=[]
    for label in names:
        r={"metric":label}
        for a in ARMS:
            r.update({a+"_"+k:v for k,v in zip(["count","n","percent"],counts(a,label))})
        scores.append(r)
    csv_out(path("scores.csv"),scores)
    csv_out(path("review.csv"),reviews)
    pairs=[]
    for before,after in combinations(ARMS,2):
        groups={"fixed":[],"broken":[],"both_right":[],"both_wrong":[]}
        for c in CASES:
            i=c["id"]
            x,y=success[before,i],success[after,i]
            code=("both_right" if x else "both_wrong") if x==y else ("fixed" if y else "broken")
            groups[code].append(i)
        diff=len(groups["fixed"])-len(groups["broken"])
        pairs.append(dict(baseline=before,comparison=after,**{k:len(v) for k,v in groups.items()},
                       net_cases=diff,delta_pp=round(100*diff/len(CASES),1),
                       fixed_ids=" ".join(groups["fixed"]),broken_ids=" ".join(groups["broken"])))
    csv_out(path("paired.csv"),pairs)
    model=manifest["engine"]["model"]
    digest=manifest["engine"]["digest"]
    ollama=manifest["engine"]["ollama"]
    lines=["# SAPD pilot results","",f"{model} on Ollama {ollama}. Model digest `{digest}`.","",
           "72 synthetic cases, three conditions, one response per combination. These are controlled variants of one rule family.",
           "", "| Measure | Policy | History | Summary |","|---|---:|---:|---:|"]
    def pretty(a,label):
        c,n,p=counts(a,label)
        return f"{c}/{n} ({p:.1f}%)" if n else "—"
    for label in names:
        lines.append("| "+" | ".join([label]+[pretty(a,label) for a in ARMS])+" |")
    lines+=["","## Paired routing changes","",
            "| Change | Fixed | Broken | Both right | Both wrong | Net change (pp) |",
            "|---|---:|---:|---:|---:|---:|"]
    for p in pairs:
        lines.append(f"| {p['baseline']} → {p['comparison']} | {p['fixed']} | {p['broken']} | {p['both_right']} | {p['both_wrong']} | {signed(p['delta_pp'])} |")
    note=("Routing requires the correct policy version, step and both branches. The primary comparison is history against policy. "
          "An invalid or truncated output fails the accuracy checks. Report errors alongside false-question counts. "
          "Preference is scored separately because the policy-only condition has no evidence of local practice. "
          "Read the explanations before drawing conclusions. The study tests supplied context and cannot establish the effect of training, retrieval quality or real-world outcomes.")
    lines+=["",note,""]
    path("report.md").write_text("\n".join(lines),encoding="utf-8")
    esc=html.escape
    def table(head,rows):
        return ("<div class='scroll'><table><thead><tr>"+"".join("<th>"+esc(str(c))+"</th>" for c in head)+
                "</tr></thead><tbody>"+"".join("<tr>"+"".join("<td>"+esc(str(c))+"</td>" for c in r)+"</tr>" for r in rows)+"</tbody></table></div>")
    doc=["""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SAPD pilot comparison</title><style>
*{box-sizing:border-box}body{margin:auto;max-width:1060px;padding:36px 22px 72px;color:#183244;background:#fff;font:16px/1.52 system-ui,sans-serif}
h1,h2{letter-spacing:-.035em;line-height:1.18}h1{font: bold clamp(32px,5vw,52px)/1.14 Georgia,serif;margin:8px 0}
h2{font-size:24px;margin:34px 0 12px}small,summary{font-weight:640;color:#08665e}p{max-width:86ch}code{overflow-wrap:anywhere}
table{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
th,td{padding:11px 10px;text-align:right;border-bottom:1px solid #d7e2e7;vertical-align:top}th{background:#eff5f6;text-align:right}
td:first-child,th:first-child{text-align:left}td:not(:first-child){white-space:nowrap}
.scroll{overflow:auto} .bars{margin:22px 0}.bar{display:grid;grid-template-columns:5em 1fr 9em;align-items:center;margin:10px 0;gap:12px}
.bar i{display:block;background:#067970;height:16px}.bar span{background:#e9f0f2}.bar b{text-align:right;font-variant-numeric:tabular-nums}
details{border-top:1px solid #ddd;padding:12px 0;break-inside:avoid}summary{cursor:pointer}details p{margin:8px 0;overflow-wrap:anywhere}
@media print{body{padding:0;font-size:11pt}details:not([open]){display:none}table{font-size:9pt}th,td{padding:5px}h2{break-after:avoid}.bar b{font-size:10pt}}
</style><main><small>SAPD &nbsp; / &nbsp; SYNTHETIC CLAIMS PILOT</small><h1>Does company history help?</h1>""",
        f"<p>{esc(model)} on Ollama {esc(ollama)}. Each of 72 matched cases was evaluated under three conditions.</p>",
        "<h2>Correct rule, routing step and conditional paths</h2><div class='bars'>"]
    for a in ARMS:
        c,n,p=counts(a,names[0])
        doc.append(f"<div class=bar>{a.title()}<span><i style='width:{p}%'></i></span><b>{pretty(a,names[0])}</b></div>")
    doc.append("</div><p>Policy provides the rules and claim. History adds six earlier decisions. Summary replaces those decisions with a short account of local practice.</p>")
    doc.append("<h2>Which cases changed?</h2>")
    doc.append(table(["Comparison","Fixed","Broken","Both right","Both wrong","Net (pp)"],
        [[p['baseline']+" → "+p['comparison'],p['fixed'],p['broken'],p['both_right'],p['both_wrong'],signed(p['delta_pp'])] for p in pairs]))
    doc.append("<p>Fixed counts failures that became correct. Broken counts the reverse. Net change equals 100 × (fixed − broken) / 72 percentage points.</p>")
    doc.append("<h2>All measures</h2>"+table(["Measure","Policy","History","Summary"],[[l]+[pretty(a,l) for a in ARMS] for l in names]))
    doc.append(f"<p>{esc(note)}</p><details><summary>Reproduction details</summary><p>Digest <code>{esc(digest)}</code></p><p>{esc(str(manifest['options']))}</p><p>{esc(str(manifest['device']))}</p></details>")
    doc.append("<h2>Review the explanations</h2><p>Cases whose routing correctness changed appear first. Expand a case to compare the responses. A check mark covers routing only.</p>")
    def split(c):
        return len({success[a,c["id"]] for a in ARMS})>1
    for c in sorted(CASES,key=lambda c:not split(c)):
        i=c["id"]
        title=f"{i} · Insurer {c['org']} · {c['service_date']} · day {c['days']} · {c['channel']}"
        doc.append("<details><summary>"+esc(title)+(" · changed" if split(c) else "")+"</summary>")
        gold=pilot.reference(c,"history")
        doc.append(f"<p>Expected {esc(gold['policy'])}, {esc(gold['step'])}. Local preference with evidence: {esc(gold['preference'])}. Without evidence: none.</p>")
        for a in ARMS:
            pred,err=parse(raw[a,i])
            text=err or (" / ".join(pred[k] for k in pilot.FIELDS)+" — "+pred["explanation"])
            doc.append("<p><b>"+a.title()+(" ✓" if success[a,i] else " ✗")+"</b> "+esc(text)+"</p>")
        doc.append("</details>")
    doc.append("</main></html>")
    path("comparison.html").write_text("\n".join(doc),encoding="utf-8")
    print("\nPrimary endpoint: rule, step and branches")
    for a in ARMS:
        print(f"  {a:<8} {pretty(a,names[0])}")
    print("\nPaired changes in the primary endpoint")
    for p in pairs:
        print(f"  {p['baseline']} -> {p['comparison']}   {p['fixed']} fixed, {p['broken']} broken, {signed(p['delta_pp'])} pp")
    return outputs
