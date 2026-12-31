import os, tempfile
os.environ["SCHEMESENSE_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
from fastapi.testclient import TestClient
from app.main import app
from app import engine
from app.schemes import SCHEMES

c = TestClient(app)
G1 = """1.1 This scheme funds rooftop solar systems on public buildings.
4.2 The maximum project cost shall be Rs 15,00,000.
4.3 Notwithstanding clause 4.2, coastal Panchayats may receive up to Rs 18,00,000.
5.1 Solar panels, inverters and mounting structures are permissible. Battery storage and land purchase shall not be funded.
6.3 Net-metering approval from the electricity board is mandatory before application.
7.1 The utilisation certificate shall be submitted within 12 months of sanction.
7.2 Applications that do not meet clause 9.9 shall be rejected."""
G2 = G1.replace("Rs 15,00,000", "Rs 10,00,000").replace("12 months", "6 months")


def token(role="officer"):
    return {"Authorization": "Bearer " + c.post("/api/login", json={"mobile": "9876543210", "otp": "123456", "role": role}).json()["token"]}


def test_health_and_schemes():
    assert c.get("/api/health").json()["ok"]
    assert len(c.get("/api/schemes").json()) >= 25
    assert all(s["src"] for s in SCHEMES)            # every scheme has an official source


def test_match_explains():
    r = c.post("/api/match", json={"goal": "construct a toilet"}).json()
    ids = [m["id"] for m in r["matches"]]
    assert "pmayg" in ids and "sbmg" in ids and r["matches"][0]["why"]
    assert any(x["id"] == "pmgsy" for x in r["excluded"])
    assert c.post("/api/match", json={"goal": "tap water for houses"}).json()["matches"][0]["id"] in ("jjm", "pmayg")


def test_plan_conflicts_and_pathway():
    r = c.post("/api/plan", json={"scheme_ids": ["pmayg", "sbmg", "jjm"], "cost": 1000000}).json()
    kinds = {x["kind"] for x in r["conflicts"]}
    assert {"double_count_risk", "dependency", "pattern_mismatch"} <= kinds
    ids = [s["id"] for s in r["pathway"]["steps"]]
    assert ids.index("jjm.vap") < ids.index("sbmg.grey") < ids.index("sbmg.csc")   # cross-scheme dependency
    assert any(s["cross_department"] for s in r["pathway"]["steps"])
    assert sum(x["centre"] + x["state"] for x in r["split"]) == 3 * 1000000


def test_compliance_verdicts_and_audit():
    ev = {"pm1": {"name": "sanction.pdf", "sha256": "ab" * 32}}
    body = {"scheme_id": "pmayg", "answers": {"area_class": "plain", "assistance_per_house": "125000", "toilet_support": "12000"}, "evidence": ev}
    r = c.post("/api/check", json=body, headers=token()).json()
    v = {x["rule_id"]: x["verdict"] for x in r["results"]}
    assert v["pm1"] == "Not compliant" and v["pm2"] == "Not enough evidence" and v["pm3"] == "Needs human review"
    body["answers"]["assistance_per_house"] = "120000"
    v = {x["rule_id"]: x["verdict"] for x in c.post("/api/check", json=body, headers=token()).json()["results"]}
    assert v["pm1"] == "Compliant"
    assert c.get("/api/audit", headers=token("admin")).json()[0]["scheme_id"] == "pmayg"
    assert c.get("/api/audit", headers=token("officer")).status_code == 403
    assert c.post("/api/check", json=body).status_code == 401


def test_conditional_limits():
    s = next(x for x in SCHEMES if x["id"] == "pmgsy")
    r = engine.check(s, {"area_type": "plains", "habitation_population": "450", "already_connected": "no"}, {})
    assert r["results"][0]["verdict"] == "Not compliant"
    r = engine.check(s, {"area_type": "ne_hill_special", "habitation_population": "450", "already_connected": "no"}, {})
    assert r["results"][0]["verdict"] == "Not enough evidence"


def test_extraction_context_and_tables():
    rules = engine.extract_rules(G1)
    by = {(r["type"], r["c"]) for r in rules}
    assert ("Exception", "4.3") in by and ("Prohibited", "5.1") in by
    low = [r for r in rules if r["conf"] == "Low"]
    assert any("9.9" in r["note"] for r in low)        # unresolved cross-reference is flagged
    t = engine.parse_table_text("Category | Centre | State | Own | Ceiling\nGeneral | 30 | 30 | 40 | 1500000\nSC/ST | 50 | 30 | 30 | 1500000")
    assert t[0]["ok"] and not t[1]["ok"] and t[1]["sum"] == 110
    wrapped = engine.extract_rules("4.2 The maximum project cost\nshall be Rs 15,00,000.")
    assert wrapped[0]["val"] == 1500000


def test_version_diff_and_storage():
    d = c.post("/api/diff", json={"old": G1, "new": G2}).json()["changes"]
    assert any(x["t"] == "Tightened" for x in d)
    h = token("admin")
    c.post("/api/guidelines", data={"scheme_id": "x", "version": "v1", "text": G1}, headers=h)
    r = c.post("/api/guidelines", data={"scheme_id": "x", "version": "v2", "text": G2}, headers=h).json()
    assert r["previous"] == "v1" and r["changes"]


def test_new_panchayat_schemes_and_links():
    r = c.post("/api/plan", json={"scheme_ids": ["kki", "pmayg", "fc16", "sbmg", "bharatnet", "rgsa"], "cost": 1000000}).json()
    kinds = {(x["kind"], x["component"]) for x in r["conflicts"]}
    assert ("double_count_risk", "house construction") in kinds
    assert ("convergence", "solid waste management") in kinds
    assert ("dependency", "e-governance connectivity") in kinds


def test_16th_finance_commission_replaces_the_15th():
    ids = {s["id"] for s in SCHEMES}
    assert "fc16" in ids and "xvfc" not in ids
    s = next(x for x in SCHEMES if x["id"] == "fc16")
    low = engine.check(s, {"tied_share_pct": "45"}, {})
    assert low["results"][0]["verdict"] == "Not compliant"          # tied share is 50% of the basic grant now, not 60%
    ok = engine.check(s, {"tied_share_pct": "50"}, {"fc1": {"name": "gpdp.pdf", "sha256": "ab" * 32}})
    assert ok["results"][0]["verdict"] == "Compliant"
    assert not any("60%" in r["label"] for r in s["rules"])


def test_corrections():
    by = {s["id"]: s for s in SCHEMES}
    assert "spmr" not in by                                         # Rurban Mission was discontinued on 31 March 2022
    assert by["sagy"]["split"] is None                              # SAGY has no budget of its own
    kusum = by["pmkusum"]
    assert all(r["id"] != "ku2" or r["kind"] == "advisory" for r in kusum["rules"])   # no mandatory 30% State share
    assert not any("State contributes at least" in r["label"] for r in kusum["rules"])
    assert kusum["split"] is None
    r = engine.check(by["pmsurya"], {"is_government_building": "yes", "capacity_kw": "3", "subsidy_claimed": "78000"}, {})
    assert {x["rule_id"]: x["verdict"] for x in r["results"]}["sg1"] == "Not compliant"   # government buildings get no assistance


def test_verified_flag_is_honest():
    import urllib.parse as up
    flags = {s["id"]: s["verified"] for s in SCHEMES}
    assert sum(flags.values()) == 17 and not flags["pmkisan"] and not flags["sagy"]
    for s in SCHEMES:
        if s["verified"]:
            for _, u in s["src"]:
                q = up.urlparse(u)
                assert q.path not in ("", "/") or q.query, (s["id"], u)   # a checked scheme must cite a document, not a homepage
            assert all(r["source"].startswith("https://") for r in s["rules"])
            for r in s["rules"]:
                q = up.urlparse(r["source"]); assert q.path not in ("", "/") or q.query, (s["id"], r["id"])
            for st in s["steps"]:
                q = up.urlparse(st["source"]); assert q.path not in ("", "/") or q.query, (s["id"], st["id"])


def test_audit_hash_chain_detects_tampering():
    from app import db
    body = {"scheme_id": "jjm", "answers": {"lpcd": "55", "women_pct": "50", "mou_signed": "yes"}, "evidence": {}}
    for _ in range(3):
        assert c.post("/api/check", json=body, headers=token()).status_code == 200
    h = token("admin")
    v = c.get("/api/audit/verify", headers=h).json()
    assert v["ok"] and v["rows"] >= 3
    con = db.conn()
    con.execute("UPDATE audit SET result = '{\"Compliant\": 99}' WHERE id = (SELECT MIN(id) + 1 FROM audit WHERE hash IS NOT NULL)")
    con.commit(); con.close()
    v = c.get("/api/audit/verify", headers=h).json()
    assert not v["ok"] and v["broken_at"] is not None
    assert c.get("/api/audit/verify", headers=token("officer")).status_code == 403


def test_old_audit_table_is_migrated():
    import sqlite3, importlib
    path = os.path.join(tempfile.mkdtemp(), "old.db")
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE audit (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, user TEXT, scheme_id TEXT, result TEXT, evidence TEXT)")
    con.execute("INSERT INTO audit (ts,user,scheme_id,result,evidence) VALUES ('t','u','s','r','e')")
    con.commit(); con.close()
    from app import db
    old, db.DB_PATH = db.DB_PATH, path
    try:
        db.init()
        cols = {r["name"] for r in db.conn().execute("PRAGMA table_info(audit)")}
        assert {"prev_hash", "hash"} <= cols
        assert db.conn().execute("SELECT COUNT(*) AS n FROM audit").fetchone()["n"] == 1
    finally:
        db.DB_PATH = old
