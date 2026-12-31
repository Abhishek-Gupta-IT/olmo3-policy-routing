# Does Olmo 3 Change Its Decision When a Filing Deadline Changes?

**Abhishek Gupta · Independent Researcher · December 2026**

**Contributors**  
Simar Raina and Bipul Kumar

[Read the paper](Gupta_Claim_Routing.pdf) · [Inspect the 36 paired cases](appendix_b.csv) · [Browse all 216 scores](scored.csv) · [Verify the results](verify.py)

An electronic claim filed 45 days after service is late under a 30-day deadline and timely under a 60-day deadline. Change only the service date so that a new rule takes effect. Does the model change the route?

In this run, Olmo 3 7B Instruct selected the correct policy on **both dates in all 12 pairs** that required a different action when it saw the policies alone. It changed its action in **0 of 12**. The two prompts with historical evidence also produced zero required switches.

All claims, insurers, examples and rules are fictional. This study tests routing decisions. It uses no patient data and makes no coverage, payment or clinical determinations.

## Reproduce the counts offline

Download the repository as a ZIP and extract it, or clone it. Run the following from the project directory with Python 3.9 or later. No GPU, weights, network access or third-party packages are needed.

```bash
python3 verify.py
```

The verifier checks hashes, derives the answer key, reconstructs the shuffled order, decodes every recorded output, reconciles the scores and checks all 36 paired rows per condition. A successful run ends with `Verified 72 synthetic cases, 216 responses and 36 matched pairs per condition.` The checks establish internal consistency with this release. They cannot authenticate the original hardware or guarantee that new inference will yield identical text.

## Findings

Each column covers the same 72 cases. Counts refer to the recorded NVIDIA DGX Spark run.

| Measure | Policies alone | Six past cases | History summary |
| --- | ---: | ---: | ---: |
| Full match, primary outcome | 31/72 | 7/72 | 24/72 |
| Correct routing action | 53/72 | 44/72 | 47/72 |
| Correct policy version | 71/72 | 51/72 | 42/72 |
| Timely filings flagged late | 5/30 | 22/30 | 18/30 |
| Late filings identified | 28/36 | 36/36 | 36/36 |
| Asked when the channel mattered | 0/6 | 0/6 | 0/6 |
| Action changed when required | 0/12 | 0/12 | 0/12 |
| Action changed when unnecessary | 5/24 | 4/24 | 2/24 |
| Both actions correct on stable pairs | 18/24 | 14/24 | 17/24 |

Six examples corrected eight late decisions and introduced 17 false alarms on timely filings. For an example, look up **c010** and **c028** in [scored.csv](scored.csv). Both are electronic day-45 filings for A. Without history the model chose routine twice. With examples it chose late twice. A check on either date alone could make one approach look reliable.

### Task and scoring

- The 72 variants cross two fictional insurers, two service dates, six elapsed times (23, 30, 31, 45, 60 and 61 days), and three channels (electronic, paper or unknown). P1 applies on June 30, 2025. P2 applies on July 1. P1 allows 30 days for both channels. P2 allows 60 for electronic and 30 for paper. Deadlines are inclusive.
- The model must ask for the missing channel only when the answer changes the route. This occurs on days 31, 45 and 60 under P2. The electronic branch is then routine and the paper branch is late. Otherwise both branch values must be `none`.
- A **full match** requires the policy, action and both branch values. The preference and free-text explanation are separate. The primary comparison was six examples against policies alone. Action-only, pair and error analyses are exploratory.
- Each request used a fresh context containing both policies. The historical examples and their summary concern P1. The order of all 216 requests was shuffled with seed 20261229. A separate day-44 format check was excluded. There was no retrieval system.

## Files

| File | Purpose |
| --- | --- |
| [answer_key.csv](answer_key.csv) | Case facts and reference outputs for the 72 variants |
| [policy.jsonl](policy.jsonl), [history.jsonl](history.jsonl), [summary.jsonl](summary.jsonl) | Exact input messages, keyed by case ID for each condition |
| [run.json](run.json) | Model digest, generation options, schema, shuffled order, dates, environment and original archive hash |
| [responses.jsonl](responses.jsonl) | Recorded response objects in run order, including explanations and timings |
| [scored.csv](scored.csv) | Expected and observed values joined by condition and case ID. The indicators are action (`ok`), policy (`rule`), both, full match, and conditional-only errors (`fieldonly`). |
| [appendix_b.csv](appendix_b.csv) | P1 and P2 outputs in each cell. The five positions encode policy, action, electronic branch, paper branch and preference. R = routine, L = late, Q = ask, S = specialist, D = request reason and a dot = none. |
| [pilot.py](pilot.py), [experiment.py](experiment.py), [compare.py](compare.py) | Case and prompt construction, local inference, scoring and reporting |
| [dgx.py](dgx.py), [selftest.py](selftest.py) | Linux DGX launcher and offline simulations of its checks, resume and comparison behavior |
| [original_hashes.json](original_hashes.json), [SHA256SUMS](SHA256SUMS) | Original core code and input hashes, and release checksums respectively |
| [build_paper.py](build_paper.py) | ReportLab source adapted to rebuild the PDF, figures and tables from the public evidence files |

### Run a new experiment

The original run used a DGX Spark (GB10), driver 580.196.11, Python 3.12.3, Ollama 0.40.26 and `olmo-3:7b-instruct-q8_0`. The generation settings were temperature 0, seed 42, context 4096 and output limit 512. Check the full model digest in [run.json](run.json) before comparing results. Tags can change.

On Linux or macOS, run these additional offline checks from a clean copy. Preserve file endings to keep the original source hashes valid.

```bash
python3 dgx.py check
python3 selftest.py
```

For fresh inference on a Linux DGX, make the specified model available to a local Ollama server on 127.0.0.1 port 11434. Check the GPU and model, then run with a fresh label.

```bash
nvidia-smi
OLLAMA_HOST=127.0.0.1:11434 ollama list
python3 dgx.py run replication1
python3 dgx.py compare runs/replication1.zip
```

Repeat the same run command to resume. A new label starts a separate run. The launcher checks the server version, tests the response format and saves each response. Inspect `runs/replication1/comparison.html` and the run manifest. The CLI's built-in historical comparison is to an earlier Mac pilot. Use the DGX table above for the public run. Mac item records and the original Mac model digest were not verified. A new run does not replace these archived results.

### Rebuild the paper

This optional step uses Python with ReportLab 4.4.10 and pypdf 6.21.4. It also uses the Times New Roman (regular, bold, italic), Arial (regular, bold) and Courier New (regular, bold) TrueType files. The default directory is the macOS Supplemental fonts folder. To supply licensed copies elsewhere, set `PAPER_FONTS` to a directory containing the filenames used in [build_paper.py](build_paper.py). Fonts and model weights are not distributed here.

```bash
python3 verify.py
python3 build_paper.py
```

The script writes to `build/` and leaves the archived PDF untouched. Font versions and PDF timestamps can affect the rebuilt bytes.

## Limits and disclosure

The study covers one quantized model, one prompt per condition, one rule family, one fixed example order and a single generation per input. Insurer identity and preference vary together. Summarizing the examples changes their length and content. The 216 responses are related observations. They cannot establish a mechanism or predict performance on real claims. Reversed preferences and alternative evidence orders remain untested.

ChatGPT assisted with code, analysis, figures, manuscript drafting and preparation of this repository. Olmo 3 generated the recorded responses.

## Citation

Gupta, Abhishek. 2026. *Does Olmo 3 Change Its Decision When a Filing Deadline Changes?* Independent research manuscript and replication materials. https://github.com/Abhishek-Gupta-IT/olmo3-policy-routing

For a fixed version, cite the commit used. See [CITATION.cff](CITATION.cff). This is a research manuscript with no claim of peer review. No arXiv identifier or journal DOI has been assigned to this version.
