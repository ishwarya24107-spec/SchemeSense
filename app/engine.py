"""Rule engine for SchemeSense. Deterministic logic only: the same input always gives the same result."""
import re
from collections import defaultdict
from .schemes import LINKS

def _surya(kw):
    return min(30000 * min(kw, 2) + 18000 * max(0, min(kw, 3) - 2), 78000)


FORMULAS = {"surya": _surya}
STOP = {"the", "and", "for", "with", "this", "that", "from", "want", "need", "build", "fix", "new",
        "our", "all", "are", "have", "will", "into", "make", "get", "how", "can", "use", "his", "her"}


def _toks(text):
    return [w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2 and w not in STOP]


def _stem(w):
    return w[:5]


# ---------- Feature 8 + 7: goal-to-scheme matching with reasons ----------
def match(goal, schemes):
    goal_t = _toks(goal)
    ranked, excluded = [], []
    for s in schemes:
        index = {}
        for label, text in ([("tag", t) for t in s["tags"]] + [("component", c) for c in s["components"]]
                            + [("name", s["name"]), ("category", s["cat"])]):
            for w in _toks(text):
                index.setdefault(_stem(w), (label, text))
        why, seen = [], set()
        for g in goal_t:
            hit = index.get(_stem(g))
            if hit and g not in seen:
                seen.add(g)
                why.append({"word": g, "matched_in": hit[0], "text": hit[1]})
        if why:
            ranked.append({"id": s["id"], "name": s["name"], "fit": min(95, 40 + 15 * len(why)), "why": why,
                           "source": s["src"][0]})
        else:
            excluded.append({"id": s["id"], "name": s["name"], "reason": "None of your words match this scheme's tags or components"})
    ranked.sort(key=lambda r: -r["fit"])
    return {"matches": ranked, "excluded": excluded}


# ---------- Feature 1 + 5: conflicts, convergence, dependency pathway ----------
def plan(selected_ids, cost, schemes):
    by_id = {s["id"]: s for s in schemes}
    sel = [by_id[i] for i in selected_ids if i in by_id]
    ids = {s["id"] for s in sel}
    split = [{"id": s["id"], "name": s["name"],
              "centre_pct": s["split"][0] if s["split"] else None, "state_pct": s["split"][1] if s["split"] else None,
              "centre": round(cost * s["split"][0] / 100) if s["split"] else None,
              "state": round(cost * s["split"][1] / 100) if s["split"] else None} for s in sel]
    conflicts = []
    fixed = [s for s in sel if s["split"]]
    if len({tuple(s["split"]) for s in fixed}) > 1:
        parts = ", ".join(f'{s["name"].split(" (")[0]} {s["split"][0]}:{s["split"][1]}' for s in fixed)
        conflicts.append({"kind": "pattern_mismatch", "severity": "check", "component": "cost sharing",
                          "text": f"The schemes share cost differently ({parts}). The State's share changes with each scheme, so budget them separately.",
                          "source": sel[0]["src"][0][1]})
    for l in LINKS:
        if l["a"] in ids and l["b"] in ids:
            sev = {"double_count_risk": "warning", "dependency": "info", "convergence": "info", "scope_boundary": "info"}[l["kind"]]
            conflicts.append({"kind": l["kind"], "severity": sev, "component": l["component"],
                              "text": l["text"], "source": l["source"],
                              "between": [by_id[l["a"]]["name"], by_id[l["b"]]["name"]]})
    # shared components across schemes
    comp = defaultdict(list)
    for s in sel:
        for c in s["components"]:
            comp[c].append(s["name"])
    for c, names in comp.items():
        if len(names) > 1 and not any(x["component"] == c for x in conflicts):
            conflicts.append({"kind": "shared_component", "severity": "check", "component": c,
                              "text": f"More than one selected scheme can fund '{c}'. Fund each item from one scheme only.",
                              "source": sel[0]["src"][0][1], "between": names})
    return {"split": split, "conflicts": conflicts, "pathway": pathway(sel)}


def pathway(sel):
    nodes = {}
    for s in sel:
        for st in s["steps"]:
            nodes[st["id"]] = dict(st, scheme=s["name"].split(" (")[0])
    after = {i: [a for a in n["after"] if a in nodes] for i, n in nodes.items()}
    # Kahn's algorithm with cycle detection; level = longest chain of earlier steps
    indeg = {i: len(a) for i, a in after.items()}
    out = defaultdict(list)
    for i, a in after.items():
        for p in a:
            out[p].append(i)
    ready = sorted(i for i, d in indeg.items() if d == 0)
    order, level = [], {i: 0 for i in nodes}
    while ready:
        i = ready.pop(0)
        order.append(i)
        for j in out[i]:
            level[j] = max(level[j], level[i] + 1)
            indeg[j] -= 1
            if indeg[j] == 0:
                ready.append(j)
    if len(order) != len(nodes):
        return {"error": "Circular dependency between steps", "steps": []}
    if not nodes:
        return {"steps": [], "chain_length": 0, "no_steps": [s["name"].split(" (")[0] for s in sel],
                "note": "No verified steps are recorded yet for the selected schemes."}
    # critical path = longest chain
    end = max(order, key=lambda i: level[i]) if order else None
    crit, cur = set(), end
    while cur:
        crit.add(cur)
        prev = [p for p in after[cur] if level[p] == level[cur] - 1]
        cur = prev[0] if prev else None
    steps = []
    for i in sorted(order, key=lambda x: (level[x], x)):
        n = nodes[i]
        handoff = any(nodes[p]["dept"] != n["dept"] for p in after[i])
        steps.append({"id": i, "label": n["label"], "scheme": n["scheme"], "dept": n["dept"], "level": level[i],
                      "after": after[i], "cross_department": handoff, "critical": i in crit, "source": n["source"]})
    return {"steps": steps, "chain_length": (level[end] + 1) if end else 0,
            "no_steps": [s["name"].split(" (")[0] for s in sel if not s["steps"]],
            "note": "Order and dependencies come from the cited sources. They do not publish durations, so none are invented."}


# ---------- Feature 4: evidence-aware compliance ----------
def check(scheme, answers, evidence):
    results = []
    for r in scheme["rules"]:
        verdict, note, value, limit = None, "", None, None
        kind = r["kind"]
        if kind == "advisory":
            verdict, note = "Needs human review", "An officer must confirm this point."
        else:
            raw = answers.get(r["field"])
            by = answers.get(r.get("by", ""), None)
            if raw in (None, ""):
                verdict, note = "Answer needed", "No answer given for this rule."
            elif kind in ("max_by", "min_by") and by in (None, ""):
                verdict, note = "Answer needed", "Choose the category this limit depends on."
            else:
                if kind in ("yes", "no"):
                    ok = (str(raw).lower() == ("yes" if kind == "yes" else "no"))
                    value, limit = raw, ("yes" if kind == "yes" else "no")
                else:
                    try:
                        value = float(raw)
                    except ValueError:
                        results.append(_row(r, "Answer needed", "The answer must be a number.", raw, None, evidence))
                        continue
                    if "limit" in r:
                        limit = r["limit"]
                    elif "map" in r:
                        limit = r["map"].get(by)
                    else:
                        try:
                            limit = FORMULAS[r["formula"]](*[float(answers.get(a, "")) for a in r["args"]])
                        except (ValueError, KeyError):
                            results.append(_row(r, "Answer needed", "This rule needs another answer first.", raw, None, evidence))
                            continue
                    if limit is None:
                        results.append(_row(r, "Answer needed", "Unknown category.", raw, None, evidence))
                        continue
                    ok = value <= limit if kind in ("max", "max_by", "max_formula") else value >= limit
                if not ok:
                    verdict = "Not compliant"
                    note = f"Value {value:g} against a limit of {limit}." if isinstance(value, float) else f"Expected '{limit}'."
                    if r["id"] == "vbg3":
                        note += " An unemployment allowance is payable."
                elif r["id"] not in evidence:
                    verdict, note = "Not enough evidence", f"Within the rule, but no evidence attached. Needed: {r['evidence']}."
                else:
                    verdict, note = "Compliant", "Within the rule, with evidence attached."
        results.append(_row(r, verdict, note, value, limit, evidence))
    counts = defaultdict(int)
    for x in results:
        counts[x["verdict"]] += 1
    return {"scheme": scheme["name"], "results": results, "summary": dict(counts),
            "disclaimer": "Decision support only. The officer makes the final decision."}


def _row(r, verdict, note, value, limit, evidence):
    ev = evidence.get(r["id"])
    return {"rule_id": r["id"], "rule": r["label"], "verdict": verdict, "note": note, "value": value, "limit": limit,
            "evidence_needed": r["evidence"], "evidence": ev, "source": r["source"]}


# ---------- Feature 2: context-aware rule extraction ----------
def _inr(t):
    m = re.search(r"(?:Rs\.?|₹)\s*([\d,]+)", t, re.I)
    return int(m.group(1).replace(",", "")) if m else 0


def extract_rules(text):
    clauses = []
    for line in text.split("\n"):
        m = re.match(r"^(\d+\.\d+)\s+(.*)", line)
        if m:
            clauses.append({"c": m.group(1), "t": m.group(2)})
        elif clauses and line.strip():
            clauses[-1]["t"] += " " + line.strip()  # wrapped line: join to its clause
    ids = [c["c"] for c in clauses]
    out = []
    for cl in clauses:
        t, lo = cl["t"], cl["t"].lower()
        amt = _inr(t)
        refs = [re.sub(r"[^\d.]", "", r) for r in re.findall(r"clause\s+\d+\.\d+", t, re.I)]
        base = {"c": cl["c"], "src": t, "conf": "High", "note": ""}
        for r in refs:
            if r not in ids:
                base["conf"], base["note"] = "Low", f"Refers to clause {r}, which is not in the text"
        def add(**kw):
            out.append({**base, **kw})
        if re.search(r"notwithstanding|unless|except", lo) and amt and refs:
            m = re.search(r",\s*(.*?)\s+may", t, re.I)
            add(type="Exception", key="exc:" + cl["c"], val=amt,
                d=f"Overrides clause {refs[0]} for {m.group(1) if m else 'a stated case'}: limit Rs {amt:,}")
        elif amt and re.search(r"maximum|ceiling|limit|up to", lo):
            add(type="Financial", key="max", val=amt, d=f"Maximum project cost Rs {amt:,}")
        elif re.search(r"permissible|allowed|not be funded|ineligible", lo):
            for sent in re.split(r"\.\s+", t):
                ban = bool(re.search(r"not be funded|ineligible|not permissible", sent))
                names = re.sub(r"\s+(shall|are|is)\s+.*$", "", sent, flags=re.I).rstrip(".")
                for item in re.split(r",\s*|\s+and\s+", names):
                    item = item.strip()
                    if item:
                        add(type="Prohibited" if ban else "Permitted", key=("ban:" if ban else "ok:") + item.lower(),
                            d=("Not funded: " if ban else "Permitted: ") + item)
        elif re.search(r"mandatory|required|approval", lo) and "utilisation" not in lo:
            add(type="Approval", key="ap:" + re.sub(r"[^a-z]", "", lo)[:28],
                d=re.sub(r" (is|are) (mandatory|required).*", "", t, flags=re.I) + " (needed before application)")
        elif re.search(r"within (\d+) (month|day)", lo):
            m = re.search(r"within (\d+) (month|day)", lo)
            add(type="Timeline", key="time", val=int(m.group(1)) * (30 if m.group(2) == "month" else 1),
                d=f"Utilisation certificate within {m.group(1)} {m.group(2)}s")
        elif "this scheme" in lo:
            add(type="Scope", key="scope", d=t)
        else:
            add(type="Note", key="n:" + cl["c"], d=t, conf="Low")
    return out


# ---------- Feature 6: financial table extraction and reconciliation ----------
def parse_table_text(text):
    rows = [[c.strip() for c in l.split("|")] for l in text.strip().split("\n") if l.strip()]
    return reconcile(rows)


def reconcile(rows):
    """rows[0] is the header. Finds Centre / State / own-share columns and checks they total 100."""
    if not rows:
        return []
    head = [h.lower() for h in rows[0]]
    def col(*names):
        for i, h in enumerate(head):
            if any(n in h for n in names):
                return i
        return None
    ci, si = col("centre", "center", "central"), col("state")
    oi = col("own", "beneficiary", "gp", "panchayat", "other")
    ki = col("ceiling", "limit", "maximum")
    if ci is None or si is None:
        return []
    out = []
    for r in rows[1:]:
        try:
            n = [float(r[ci]), float(r[si]), float(r[oi]) if oi is not None else 0.0]
        except (ValueError, IndexError):
            continue
        cap = 0
        if ki is not None:
            try:
                cap = float(re.sub(r"[^\d.]", "", r[ki]) or 0)
            except ValueError:
                cap = 0
        total = sum(n)
        out.append({"cat": r[0], "n": n, "cap": cap, "sum": total, "ok": abs(total - 100) < 0.01})
    return out


# ---------- Feature 3: version change impact ----------
def diff_rules(old, new):
    mo = {r["type"] + r["key"]: r for r in old}
    mn = {r["type"] + r["key"]: r for r in new}
    out = []
    for k, n in mn.items():
        p = mo.get(k)
        if not p:
            out.append({"t": "Added", "c": "warn", "m": f'{n["d"]} (Cl. {n["c"]})'})
        elif n.get("val") is not None and p.get("val") != n.get("val"):
            lower = n["val"] < p["val"]
            out.append({"t": "Tightened" if lower else "Relaxed", "c": "bad" if lower else "ok",
                        "m": f'{p["d"]} → {n["d"]} (Cl. {n["c"]})'})
    for k, p in mo.items():
        if k not in mn:
            out.append({"t": "Removed", "c": "ok", "m": f'{p["d"]} (Cl. {p["c"]})'})
    return out
