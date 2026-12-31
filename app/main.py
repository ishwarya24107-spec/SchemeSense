import base64, hashlib, hmac, io, json, os, time
from datetime import datetime, timezone
from typing import Dict, List, Optional
from fastapi import FastAPI, Header, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from . import db, engine
from .schemes import CHECKED

SECRET = os.environ.get("SCHEMESENSE_SECRET", "change-me-in-production").encode()
DEMO_OTP = os.environ.get("SCHEMESENSE_DEMO_OTP", "123456")  # demo only: replace with a real OTP provider
app = FastAPI(title="SchemeSense API", version="1.0",
              description="Funding finder and compliance checker for district officers. Decision support only.")
db.init()
STATIC = os.path.join(os.path.dirname(__file__), "static")


# ----- tiny signed-token auth (demo). Production: use the State identity / OTP service -----
def make_token(mobile, role):
    body = base64.urlsafe_b64encode(json.dumps({"m": mobile, "r": role, "exp": int(time.time()) + 8 * 3600}).encode()).decode()
    sig = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def user_from(authorization: Optional[str], need_admin=False):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Sign in first")
    try:
        body, sig = authorization[7:].split(".")
        good = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()
        data = json.loads(base64.urlsafe_b64decode(body))
        if not hmac.compare_digest(sig, good) or data["exp"] < time.time():
            raise ValueError
    except Exception:
        raise HTTPException(401, "Invalid or expired token")
    if need_admin and data["r"] != "admin":
        raise HTTPException(403, "Admin only")
    return data


GENESIS = "GENESIS"


def audit_hash(prev, ts, user, scheme_id, result, evidence):
    """Each audit entry stores a SHA-256 of its own content plus the previous entry's hash.
    Editing or deleting an old row changes its hash, which breaks every later link in the chain."""
    return hashlib.sha256("|".join([prev, ts, user, scheme_id, result, evidence]).encode()).hexdigest()


class OtpIn(BaseModel):
    mobile: str

class LoginIn(BaseModel):
    mobile: str
    otp: str
    role: str = "officer"

class MatchIn(BaseModel):
    goal: str

class PlanIn(BaseModel):
    scheme_ids: List[str]
    cost: float = 0

class CheckIn(BaseModel):
    scheme_id: str
    answers: Dict[str, str] = {}
    evidence: Dict[str, dict] = {}   # rule_id -> {"name": ..., "sha256": ...}

class ExtractIn(BaseModel):
    text: str
    table: str = ""

class DiffIn(BaseModel):
    old: str
    new: str


@app.get("/api/health")
def health():
    return {"ok": True, "checked": CHECKED, "schemes": len(db.schemes())}


@app.post("/api/otp")
def otp(b: OtpIn):
    if len(b.mobile) != 10 or not b.mobile.isdigit():
        raise HTTPException(400, "Enter a 10-digit mobile number")
    return {"sent": True, "demo_otp": DEMO_OTP}  # demo mode shows the OTP on screen


@app.post("/api/login")
def login(b: LoginIn):
    if b.otp != DEMO_OTP or b.role not in ("officer", "admin"):
        raise HTTPException(401, "Wrong OTP")
    return {"token": make_token(b.mobile, b.role), "role": b.role}


@app.get("/api/schemes")
def schemes():
    return db.schemes()


@app.get("/api/schemes/{sid}")
def scheme(sid: str):
    for s in db.schemes():
        if s["id"] == sid:
            return s
    raise HTTPException(404, "Unknown scheme")


@app.post("/api/match")
def match(b: MatchIn):
    return engine.match(b.goal, db.schemes())


@app.post("/api/plan")
def plan(b: PlanIn):
    return engine.plan(b.scheme_ids, b.cost, db.schemes())


@app.post("/api/check")
def check(b: CheckIn, authorization: Optional[str] = Header(None)):
    u = user_from(authorization)
    s = next((x for x in db.schemes() if x["id"] == b.scheme_id), None)
    if not s:
        raise HTTPException(404, "Unknown scheme")
    res = engine.check(s, b.answers, b.evidence)
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result, evidence = json.dumps(res["summary"]), json.dumps(b.evidence)
    c = db.conn()
    c.execute("BEGIN IMMEDIATE")          # one writer at a time, so two checks cannot share a previous hash
    last = c.execute("SELECT hash FROM audit WHERE hash IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    prev = last["hash"] if last else GENESIS
    h = audit_hash(prev, ts, u["m"], b.scheme_id, result, evidence)
    c.execute("INSERT INTO audit (ts, user, scheme_id, result, evidence, prev_hash, hash) VALUES (?,?,?,?,?,?,?)",
              (ts, u["m"], b.scheme_id, result, evidence, prev, h))
    c.commit(); c.close()
    return res


@app.get("/api/audit")
def audit(authorization: Optional[str] = Header(None)):
    user_from(authorization, need_admin=True)
    c = db.conn()
    rows = [dict(r) for r in c.execute("SELECT id, ts, user, scheme_id, result, evidence, hash FROM audit ORDER BY id DESC LIMIT 50")]
    c.close()
    return rows


@app.get("/api/audit/verify")
def audit_verify(authorization: Optional[str] = Header(None)):
    user_from(authorization, need_admin=True)
    c = db.conn()
    rows = c.execute("SELECT id, ts, user, scheme_id, result, evidence, prev_hash, hash FROM audit WHERE hash IS NOT NULL ORDER BY id").fetchall()
    legacy = c.execute("SELECT COUNT(*) AS n FROM audit WHERE hash IS NULL").fetchone()["n"]
    c.close()
    prev = GENESIS
    for r in rows:
        ok = r["prev_hash"] == prev and r["hash"] == audit_hash(prev, r["ts"], r["user"], r["scheme_id"], r["result"], r["evidence"])
        if not ok:
            return {"ok": False, "rows": len(rows), "broken_at": r["id"], "legacy_unchained": legacy,
                    "message": f"Chain broken at entry #{r['id']}: this entry or an earlier one was changed or deleted."}
        prev = r["hash"]
    return {"ok": True, "rows": len(rows), "broken_at": None, "legacy_unchained": legacy,
            "message": f"Chain intact: {len(rows)} entries verified." + (f" {legacy} older entries predate the chain." if legacy else "")}


@app.post("/api/extract")
def extract(b: ExtractIn):
    return {"rules": engine.extract_rules(b.text), "table": engine.parse_table_text(b.table) if b.table.strip() else []}


@app.post("/api/diff")
def diff(b: DiffIn):
    return {"changes": engine.diff_rules(engine.extract_rules(b.old), engine.extract_rules(b.new))}


@app.post("/api/extract-pdf")
async def extract_pdf(file: UploadFile = File(...)):
    import pdfplumber
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "PDF is larger than 15 MB")
    text_pages, rows = [], []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages:
                text_pages.append(page.extract_text() or "")
                for tbl in page.extract_tables():
                    rows.extend(engine.reconcile([[(c or "").strip() for c in r] for r in tbl]))
    except Exception:
        raise HTTPException(400, "Could not read this PDF")
    text = "\n".join(text_pages).strip()
    if len(text) < 40:
        return JSONResponse({"error": "No readable text. This may be a scanned PDF; OCR is not included."}, status_code=422)
    return {"pages": len(text_pages), "text": text, "rules": engine.extract_rules(text), "table": rows}


@app.post("/api/guidelines")
def save_guideline(scheme_id: str = Form(...), version: str = Form(...), text: str = Form(...),
                   authorization: Optional[str] = Header(None)):
    """Admin stores a new guideline version and gets the change report against the previous one."""
    user_from(authorization, need_admin=True)
    rules = engine.extract_rules(text)
    c = db.conn()
    prev = c.execute("SELECT rules, version FROM guidelines WHERE scheme_id=? ORDER BY id DESC LIMIT 1", (scheme_id,)).fetchone()
    c.execute("INSERT INTO guidelines (scheme_id, version, ts, text, rules) VALUES (?,?,?,?,?)",
              (scheme_id, version, datetime.now(timezone.utc).isoformat(timespec="seconds"), text, json.dumps(rules)))
    c.commit(); c.close()
    return {"saved": version, "previous": prev["version"] if prev else None,
            "changes": engine.diff_rules(json.loads(prev["rules"]), rules) if prev else []}


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"))

app.mount("/static", StaticFiles(directory=STATIC), name="static")
