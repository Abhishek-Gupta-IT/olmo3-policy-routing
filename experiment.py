"""Paired SAPD experiment on a local Ollama server. See README.md."""
import argparse
import datetime
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import random
import subprocess
import sys
import time
import zipfile

import pilot
import compare

HERE = Path(__file__).resolve().parent
MODEL = "olmo-3:7b-instruct-q8_0"
OPTS = dict(temperature=0, seed=42, num_ctx=4096, num_predict=512)
ORDER_SEED = 20261229
FILES = ["pilot.py", "experiment.py", "compare.py", "answer_key.csv"] + [a+".jsonl" for a in pilot.ARMS]

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def get_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def save(path, val):
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(val, indent=2, ensure_ascii=False)+"\n",encoding="utf-8")
    os.replace(tmp, path)

def api(endpoint, payload=None):
    conn = http.client.HTTPConnection("127.0.0.1",11434,timeout=300)
    try:
        if payload is None:
            conn.request("GET","/api/"+endpoint)
        else:
            conn.request("POST","/api/"+endpoint,json.dumps(payload),{"Content-Type":"application/json"})
        reply = conn.getresponse()
        text = reply.read().decode("utf-8")
        if reply.status != 200:
            raise RuntimeError(f"Ollama returned HTTP {reply.status} on {endpoint}. {text[:300]}")
        return json.loads(text)
    except (OSError,http.client.HTTPException) as e:
        raise RuntimeError(f"Local Ollama on 127.0.0.1:11434 failed. Check the service and try again. {e}") from e
    finally:
        conn.close()

def version(model):
    if "cloud" in model.lower():
        raise ValueError("Use a locally installed model.")
    m = next((v for v in api("tags")["models"] if model in (v.get("name"),v.get("model"))),None)
    if not m or not m.get("digest"):
        raise ValueError(f"Model not found locally. Check ollama list and pull {model} on the Mac.")
    if m.get("remote_host") or m.get("remote_model"):
        raise ValueError("Remote model detected. Use the local weights.")
    return {"model":model,"digest":m["digest"],"details":m.get("details",{}),
            "ollama":api("version")["version"]}

def ask(model, text):
    t0=time.monotonic()
    resp = api("chat",{"model":model,"messages":[{"role":"user","content":text}],
                      "format":pilot.SCHEMA,"stream":False,"options":OPTS,"keep_alive":"10m"})
    if not resp.get("done") or not isinstance(resp.get("message",{}).get("content"),str):
        raise RuntimeError("Incomplete response from Ollama. Rerun to resume.")
    return {"finished_utc":now(),"elapsed_s":round(time.monotonic()-t0,4),"response":resp}

def fingerprint():
    return {f:hashlib.sha256((HERE/f).read_bytes()).hexdigest() for f in FILES}

def device():
    def setting(key):
        try:
            return subprocess.check_output(["/usr/sbin/sysctl","-n",key],text=True,
                                           stderr=subprocess.DEVNULL,timeout=5).strip()
        except (OSError,subprocess.SubprocessError):
            return "unavailable"
    return dict(model=setting("hw.model"),chip=setting("machdep.cpu.brand_string"),
                unified_memory_bytes=setting("hw.memsize"),macOS=platform.mac_ver()[0],
                os=platform.system(),kernel=platform.release(),
                architecture=platform.machine(),python=platform.python_version())

def prompts():
    lookup = {}
    for a in pilot.ARMS:
        for c,r in zip(pilot.cases(),pilot.read_rows(HERE/(a+".jsonl"))):
            if (c["id"]!=r["id"] or
                r["prompt"]!=pilot.prompts(c["org"],c["service_date"],c["days"],c["channel"],a)):
                raise ValueError("Pilot files disagree with the original design.")
            lookup[a,c["id"]] = r["prompt"]
        if len(pilot.read_rows(HERE/(a+".jsonl"))) != 72:
            raise ValueError("Expected 72 stimuli per condition.")
    if len(lookup)!=216:
        raise ValueError("Expected 216 prompts.")
    return lookup

def smoke(model):
    meta=version(model)
    print(f"Checking {model}, digest {meta['digest']}, Ollama {meta['ollama']}",flush=True)
    # Day 44 is outside the scored day set. This is a format test only.
    r=ask(model,pilot.prompts("A","2025-07-01",44,"unknown","history"))
    parsed,reason=compare.parse(r)
    if reason:
        raise RuntimeError(f"Smoke test failed. {reason}. {r['response']['message']['content'][:400]}")
    print(json.dumps(parsed,indent=2,ensure_ascii=False))
    print("PASS. Local structured output works. Day 44 is unscored. Check GPU use with ollama ps.")

def read_sample(path, a, i, meta, j):
    rec=get_json(path)
    if (rec["arm"],rec["id"],rec["digest"],rec["sequence"])!=(a,i,meta["digest"],j):
        raise ValueError(f"Inconsistent saved result {path}. Preserve it and use a new run folder.")
    return rec

def report(folder):
    manifest=get_json(folder/"experiment.json")
    if manifest["files_sha256"]!=fingerprint():
        raise ValueError("The script or dataset has changed since this run.")
    if not manifest.get("completed_utc"):
        raise ValueError("Run incomplete. Resume it with the run command before reporting.")
    rows={}
    saved=[]
    for j,(a,i) in enumerate(manifest["order"],1):
        p=folder/"raw"/f"{a}-{i}.json"
        rows[a,i]=read_sample(p,a,i,manifest["engine"],j)
        saved.append(p)
    if rows.keys()!=prompts().keys() or len(saved)!=216:
        raise ValueError("Expected exactly 216 matched responses.")
    outputs=compare.render(folder,manifest,rows)
    archive=folder.parent/(folder.name+".zip")
    tmp=folder.parent/(folder.name+".zip.part")
    with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for p in [folder/"experiment.json"]+saved+outputs:
            z.write(p,arcname=folder.name+"/"+p.relative_to(folder).as_posix())
    tmp.replace(archive)
    print("Report:",folder/"comparison.html")
    print("Results bundle:",archive)

def run(folder,model):
    lookup=prompts()
    meta=version(model)
    manifest=folder/"experiment.json"
    setup=dict(engine=meta,options=OPTS,order_seed=ORDER_SEED,files_sha256=fingerprint(),device=device())
    if manifest.exists():
        info=get_json(manifest)
        changed=[k for k,v in setup.items() if info.get(k)!=v]
        if changed:
            raise ValueError("Run settings changed ("+", ".join(changed)+"). Use --out run02 for a separate run.")
    else:
        if (folder/"raw").exists() or (folder.parent/(folder.name+".zip")).exists():
            raise ValueError("Existing run files without a manifest. Use a new --out directory.")
        order=list(lookup)
        random.Random(ORDER_SEED).shuffle(order)
        info=dict(setup,order=order,started_utc=now(),sessions_utc=[])
        save(manifest,info)
    if info.get("completed_utc"):
        print("Run already complete. Rebuilding the report without new inference.")
        report(folder)
        return
    raw=folder/"raw"
    raw.mkdir(exist_ok=True)
    info["sessions_utc"].append(now())
    save(manifest,info)
    print(f"Model {model}   Ollama {meta['ollama']}   Digest {meta['digest']}",flush=True)
    for j,(a,i) in enumerate(info["order"],1):
        path=raw/f"{a}-{i}.json"
        if path.exists():
            read_sample(path,a,i,meta,j)
            continue
        if j%24==0 and version(model)!=meta:
            raise ValueError("Model or Ollama version changed during the run. Use a new run folder.")
        rec=dict(ask(model,lookup[a,i]),id=i,arm=a,sequence=j,digest=meta["digest"])
        save(path,rec)
        if "loaded_model_sample" not in info:
            try:
                current=next((m for m in api("ps")["models"] if m.get("digest")==meta["digest"]),{})
                info["loaded_model_sample"]={k:current.get(k) for k in ("name","size","size_vram","context_length")}
            except (RuntimeError,KeyError,ValueError):
                info["loaded_model_sample"]={"note":"unavailable"}
            save(manifest,info)
        _,err=compare.parse(rec)
        print(f"{j:3d}/216  {a:7s}  {i}  {rec['elapsed_s']:.2f}s  {err or ''}",flush=True)
    if version(model)!=meta:
        raise ValueError("Model or Ollama version changed during the run. Use a new run folder.")
    info["completed_utc"]=now()
    save(manifest,info)
    report(folder)

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command",choices=("smoke","run","report"))
    cli.add_argument("--model",default=MODEL,help="Exact installed local tag, including its size and quantization.")
    cli.add_argument("--out",type=Path,default=Path("results"),help="A dedicated run directory.")
    args=cli.parse_args()
    if args.command=="smoke":
        smoke(args.model)
        return
    folder=args.out.resolve()
    if folder==HERE or folder==Path.cwd().resolve() or folder==Path.home():
        raise ValueError("Specify a dedicated results subdirectory.")
    if args.command=="run":
        folder.mkdir(parents=True,exist_ok=True)
    with (folder/".sapd.lock").open("a") as f:
        try:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another SAPD process holds this run directory. Let it finish.")
        if args.command=="run":
            run(folder,args.model)
        else:
            report(folder)

if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Stopped. Rerun the same command to resume from the last saved response.")
    except (OSError,ValueError,KeyError,RuntimeError) as e:
        sys.exit("SAPD stopped. "+str(e))
