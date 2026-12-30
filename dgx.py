"""SAPD Experiment 01. Local DGX launcher and independent run comparison."""
import argparse
import fcntl
import hashlib
import json
import os
import platform
import random
import re
import statistics
import subprocess
import sys
import zipfile
from pathlib import Path

import pilot
import experiment as exp
import compare

ROOT = Path(__file__).resolve().parent
TARGET = "0.40.26"
ARMS = pilot.ARMS
CASES = {c["id"]: c for c in pilot.cases()}
# Values transcribed from the Experiment 01 PDF, pages 1 and 2, run 0ipGfKYu.
MAC = {"policy": (31, 54, 4, 28, 6, 0, 22, 0),
       "history": (7, 45, 21, 36, 0, 0, 18, 0),
       "summary": (24, 47, None, None, 0, 0, 8, 0)}
LABELS = ("Full match /72", "Next step /72", "Timely flagged late /30",
          "Late detected /36", "Extension step /6", "Asked when needed /6",
          "Only conditional fields wrong /72", "Invalid or truncated /72")

def require(test, message):
    if not test:
        raise ValueError(message)

def validate():
    expected = exp.get_json(ROOT/"original_hashes.json")
    require(exp.fingerprint() == expected, "Original code or inputs changed. Use a fresh copy.")
    prompts = exp.prompts()
    order = list(prompts)
    random.Random(exp.ORDER_SEED).shuffle(order)
    require(len(CASES) == 72 and len(order) == 216, "Unexpected case count.")
    for arm in ARMS:
        steps = [pilot.reference(c, arm)["step"] for c in CASES.values()]
        require([steps.count(k) for k in ("routine", "late", "ask_channel")] == [30,36,6],
                "Unexpected reference labels.")
    return [list(k) for k in order]

def machine(label):
    require(platform.system() == "Linux", "Run the scored experiment on the Linux DGX.")
    gpus = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
        text=True, timeout=15).strip()
    require(gpus and "No devices" not in gpus, "No NVIDIA GPU found.")
    return dict(node=label, gpu_driver=gpus, os=platform.system(),
                kernel=platform.release(), architecture=platform.machine(),
                python=platform.python_version(),
                launcher_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())

def check_manifest(manifest, order):
    fingerprints = manifest["files_sha256"]
    for f, digest in exp.fingerprint().items():
        require(fingerprints.get(f) == digest, "Source or input mismatch: " + f)
    require(manifest["order"] == order and manifest["order_seed"] == exp.ORDER_SEED,
            "Different prompt order.")
    require(manifest["options"] == exp.OPTS and manifest["engine"]["model"] == exp.MODEL,
            "Model tag or generation settings differ.")
    require(bool(manifest["engine"]["digest"]), "No model digest.")

def load_archive(path, order):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        roots = [n[:-len("experiment.json")] for n in names
                 if n == "experiment.json" or n.endswith("/experiment.json")]
        require(len(roots) == 1 and len(set(names)) == len(names),
                "Use a single original results ZIP containing experiment.json and raw responses.")
        root = roots[0]
        def read(name):
            info = z.getinfo(root + name)
            require(info.file_size < 4_000_000, "Unexpected record size.")
            return json.loads(z.read(info))
        m = read("experiment.json")
        check_manifest(m, order)
        require(m.get("completed_utc"), "Run is incomplete.")
        data = {}
        for j, (arm, ident) in enumerate(order, 1):
            r = read(f"raw/{arm}-{ident}.json")
            require((r["arm"], r["id"], r["sequence"], r["digest"]) ==
                    (arm, ident, j, m["engine"]["digest"]), "Mismatched response " + ident)
            require(r["response"].get("done") is True, "Incomplete response " + ident)
            data[arm, ident] = r
        return m, data

def evaluate(data):
    metrics, rows = {}, {}
    for arm in ARMS:
        totals = [0]*len(LABELS)
        for ident, case in CASES.items():
            pred, issue = compare.parse(data[arm, ident])
            gold = pilot.reference(case, arm)
            step = pred.get("step", "")
            ok = step == gold["step"]
            both = ok and pred.get("policy") == gold["policy"]
            full = all(pred.get(k) == gold[k] for k in pilot.FIELDS[:-1])
            extended = gold["policy"] == "P2" and case["channel"] == "electronic" and 30 < case["days"] <= 60
            counts = (full, ok, gold["step"] == "routine" and step == "late",
                      gold["step"] == "late" and ok, extended and ok,
                      gold["step"] == "ask_channel" and ok, both and not full, bool(issue))
            totals = [x + int(y) for x,y in zip(totals,counts)]
            rows[arm, ident] = (full, ok, tuple(pred.get(k, "") for k in pilot.FIELDS), issue)
        metrics[arm] = totals
    return metrics, rows

def summarize(archives, order, csv_path=None):
    baseline = None
    for path in archives:
        manifest, raw = load_archive(path, order)
        metrics, rows = evaluate(raw)
        engine = manifest["engine"]
        print("\n", path, " | Ollama", engine["ollama"], " | digest", engine["digest"])
        if engine["ollama"] != TARGET:
            print("VERSION DIFFERENCE from the Mac report. Treat as a separate configuration.")
        print("Median seconds per scored response:", round(statistics.median(r["elapsed_s"] for r in raw.values()), 3))
        print(f"{'Measure':36} {'Policy':>10} {'History':>10} {'Summary':>10}")
        for idx, label in enumerate(LABELS):
            def cell(arm):
                count, ref = metrics[arm][idx], MAC[arm][idx]
                delta = f"{count-ref:+3}" if ref is not None else "n/a"
                return f"{count:>4} ({delta})"
            print(f"{label:36}", " ".join(cell(a) for a in ARMS))
        print("Parentheses show count differences from the Mac pilot. Next step is exploratory.")
        for n, name in enumerate(("full match","next step")):
            fixed = sum(not rows["policy",i][n] and rows["history",i][n] for i in CASES)
            lost = sum(rows["policy",i][n] and not rows["history",i][n] for i in CASES)
            print(f"Policy to six examples, {name}: {fixed} corrected, {lost} new errors.")
        if not baseline:
            baseline = (engine, rows)
            continue
        first, previous = baseline
        if any(first[k] != engine[k] for k in ("digest","ollama")):
            print("WARNING: engine or weights differ between runs. Hardware effects cannot be isolated.")
        else:
            print("Model digest and Ollama version agree between these two archives.")
        changes = []
        for a in ARMS:
            same_step = same_five = 0
            for ident in CASES:
                before, after = previous[a,ident], rows[a,ident]
                valid = not (before[3] or after[3])
                same_step += valid and before[2][1] == after[2][1]
                same_five += valid and before[2] == after[2]
                if valid and before[2] == after[2]:
                    continue
                entry = dict(condition=a, case_id=ident)
                for label, values in (("first",before), ("second",after)):
                    entry.update({label+"_"+k: v for k,v in zip(pilot.FIELDS, values[2])})
                    entry[label+"_full_match"] = int(values[0])
                    entry[label+"_error"] = values[3]
                changes.append(entry)
            print(f"{a}: same valid step {same_step}/72, all five coded fields agree {same_five}/72")
        if csv_path and changes:
            require(not csv_path.exists(), "Choose a new CSV filename.")
            compare.csv_out(csv_path, changes)
            print("Cases with differences or invalid output:", csv_path)
        elif not changes:
            print("All coded answers agree. Explanations are excluded.")

def execute(label, order, reference, allow_version):
    folder = ROOT/"runs"/label
    archive = folder.parent/(label+".zip")
    identity = machine(label)
    exp.device = lambda: identity
    folder.mkdir(parents=True, exist_ok=True)
    with (folder/".sapd.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        saved = folder/"experiment.json"
        if saved.exists():
            m = exp.get_json(saved)
            check_manifest(m, order)
            require(m["device"] == identity, "Different device or launcher. Start with a new run label.")
            if m.get("completed_utc"):
                exp.report(folder)
                return archive
        try:
            engine = exp.version(exp.MODEL)
        except ValueError as e:
            raise ValueError("Check local Ollama and model " + exp.MODEL + " on this DGX.") from e
        if reference:
            original, _ = load_archive(reference, order)
            require(original["engine"]["digest"] == engine["digest"], "Reference model digest differs.")
            print("Model digest matches the supplied results archive.")
        else:
            print("No reference ZIP. Model digest will be recorded but remains unverified against the Mac.")
        if engine["ollama"] != TARGET:
            require(allow_version, f"Found Ollama {engine['ollama']}, expected {TARGET}. "
                    "Use --allow-version-change only for a separate configuration.")
            print("VERSION DIFFERENCE. Report as a separate configuration.")
        if saved.exists():
            require(m["engine"] == engine, "Engine changed since the run began.")
        exp.smoke(exp.MODEL)
        loaded = next((x for x in exp.api("ps")["models"] if x.get("digest") == engine["digest"]), {})
        require((loaded.get("size_vram") or 0) > 0, "Ollama reported no GPU memory for this model.")
        require(loaded.get("context_length") in (None, exp.OPTS["num_ctx"]), "Unexpected context size.")
        print("GPU memory reported by Ollama (bytes):", loaded["size_vram"])
        orig_version = exp.version
        def pinned_version(model):
            actual = orig_version(model)
            require(actual == engine, "Engine changed after preflight.")
            return actual
        exp.version = pinned_version
        try:
            exp.run(folder, exp.MODEL)
        finally:
            exp.version = orig_version
    return archive

def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd",required=True)
    sub.add_parser("check",help="Offline input and settings check")
    run = sub.add_parser("run",help="Run on one Linux DGX or resume its saved responses")
    run.add_argument("label",help="Unique machine/run label, such as dgx1")
    run.add_argument("--reference",type=Path,help="Original results ZIP for strict digest check")
    run.add_argument("--allow-version-change",action="store_true")
    report = sub.add_parser("compare",help="Offline comparison of one or two completed archives")
    report.add_argument("archives",nargs="+",type=Path)
    report.add_argument("--csv",type=Path,help="New CSV for case differences between two runs")
    args = parser.parse_args()
    order = validate()
    print("Verified source files, three prompt files, answer key and 216 case-condition pairs.")
    if args.cmd == "check":
        print(exp.MODEL, exp.OPTS, "order seed", exp.ORDER_SEED)
        print("Offline check only. No model called.")
    if args.cmd == "run":
        require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,48}", args.label), "Use a short alphanumeric label.")
        result = execute(args.label, order, args.reference, args.allow_version_change)
        summarize(([args.reference] if args.reference else []) + [result], order)
    if args.cmd == "compare":
        require(len(args.archives) in (1,2) and (not args.csv or len(args.archives)==2),
                "Specify one or two archives. CSV requires two.")
        summarize(args.archives, order, args.csv)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Stopped. Use the same run command to resume.")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        sys.exit("Stopped. " + str(error))
