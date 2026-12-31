# SchemeSense

Funding finder and compliance checker for district officers (Kanniyakumari Hackathon, problem KKH-26).
A FastAPI backend with a SQLite database, a rule engine, and a myScheme-style website in English, Tamil, Hindi and Malayalam.

**Decision support only. The officer makes the final decision.**

## Run it on your computer

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 for the website and http://127.0.0.1:8000/docs for the interactive API.
Sign in with any 10-digit number. The demo OTP is shown on screen (`123456`). Choose **Admin** to see the Rule lab and the audit trail.

Run the tests: `python -m pytest -q`

## Put it online (free)

1. Push this folder to a GitHub repository.
2. On https://render.com choose **New > Blueprint** and select the repository. `render.yaml` sets everything up.
3. Render gives you one public URL that serves the website and the API.

On Render's free plan the SQLite file is wiped on each redeploy, so the audit trail resets. For real use, add a persistent disk or move to PostgreSQL.
Set `SCHEMESENSE_SECRET` to a long random value (the blueprint does this for you).

## The 8 features and where they live

| # | Feature | Code | Screen |
|---|---|---|---|
| 1 | Cross-scheme conflict and convergence detection | `engine.plan`, `schemes.LINKS` | Plan project |
| 2 | Context-aware rule extraction (exceptions, cross-references, wrapped lines) | `engine.extract_rules` | Rule lab |
| 3 | Guideline version change impact | `engine.diff_rules`, `POST /api/guidelines` | Rule lab |
| 4 | Evidence-aware compliance (SHA-256 of each evidence file, hash-chained audit trail in the database) | `engine.check`, `/api/audit` | Check proposal |
| 5 | Dependency and timeline detection (cycle check, longest chain, department hand-offs) | `engine.pathway` | Plan project |
| 6 | Financial table extraction and reconciliation (shares must total 100%) | `engine.reconcile` | Rule lab |
| 7 | Explainable recommendations (matched words and a source link on every result) | `engine.match` | Plan project |
| 8 | Goal-to-scheme matching | `engine.match` | Plan project |

Rule logic is plain Python. No AI model decides a verdict, so the same input always gives the same result.

## Data

`app/schemes.py` holds **28 schemes in 17 sectors**, plus **20 links between schemes** (double-counting risks, convergence, dependencies) and **58 automatically checkable rules** (another 17 rules are reminders that need a human).

**Only 17 schemes are marked "checked".** Those are listed in `VERIFIED_IDS` at the bottom of `app/schemes.py`, and the website shows a "Sources checked" badge for them. For each one, every figure and rule was matched to a specific official document (a PIB release, Lok Sabha or Rajya Sabha reply, Finance Commission report, or the guideline itself) and no source is a bare homepage. The other 11 schemes show **"Not yet verified"**: treat their figures as leads, not facts.

Checked: VB-G RAM G, PMAY-G, Jal Jeevan Mission 2.0, SBM-G Phase II, PMGSY-IV, 16th Finance Commission grants, RGSA, SVAMITVA, DAY-NRLM, PM-KUSUM, PM-Surya Ghar, PMKSY (Per Drop More Crop), PMMSY, Mission Amrit Sarovar, NSAP, Saksham Anganwadi and Poshan 2.0, Kalaignarin Kanavu Illam.

Not yet verified: SAGY, DDU-GKY, PM-KISAN, PMFBY, PM-RKVY, BharatNet, PMMVY, Ayushman Bharat PM-JAY, Samagra Shiksha, PM-POSHAN, AGAMT-II.

To add a scheme: add it to `app/schemes.py` with a source URL for every fact and rule. Add its id to `VERIFIED_IDS` only after checking each figure against its source. `python -m pytest -q` fails if a checked scheme cites a bare homepage or a rule has no source.

## Tamper-evident audit trail

Every compliance check is saved in the `audit` table with a SHA-256 hash of its own content plus the previous entry's hash. Editing or deleting an old row breaks every later link. An Admin can press **Verify audit chain** (or call `GET /api/audit/verify`) to see "Chain intact" or "Chain broken at entry #N". Older databases are upgraded automatically; entries from before the chain existed are reported as "predate the chain".
This detects changes; it does not stop someone with file access from rewriting the whole table and its hashes. For stronger guarantees, keep a copy of the latest hash somewhere the database admin cannot edit.

## Demo video

`demo/SchemeSense_Demo_3min.mp4` is a 3:00 walkthrough of this version, with captions in `demo/SchemeSense_Demo_3min.srt` and the narration in `demo/narration_script.md`. The voice is synthetic text-to-speech; record your own over the same script if you prefer.

## Corrections

See `CORRECTIONS.md` for what was fixed after review (16th Finance Commission, discontinued SPMRM, PM-KUSUM, SAGY, PM-Surya Ghar, unchecked-source labels, hash-chained audit trail).

## Known limits

- Rule extraction uses patterns on numbered clauses ("4.2 The maximum..."). It is not an AI model.
- Scanned PDFs need OCR, which is not included.
- Pathway steps are shown only where a source supports them. No durations are shown because the sources do not publish them.
- The login is a demo. A real deployment needs a real OTP or identity service.
- Rules cover only what the cited sources state; a rule that is not in the catalogue is not checked.
- Schemes change. Several have periods that ended in March 2026 (RGSA, PM-KUSUM, WDC-PMKSY, SBM-G Phase II); confirm the current position before relying on a figure.
- This is a prototype, not an official government portal.
