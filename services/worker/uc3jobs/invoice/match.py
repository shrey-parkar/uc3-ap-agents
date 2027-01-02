"""Supplier matching. Code only FINDS candidates (data access: same TRN, closest spellings in English, Arabic and
known aliases); the MODEL decides which supplier issued the document (invoice/agent.py), and code VALIDATES its
choice (check_choice). Bank details are compared in code, never shown to the model."""
from __future__ import annotations

import difflib
import re
import unicodedata

SUFFIXES = r"\b(l\.?l\.?c|llc|fze|fzco|fz\s*llc|trading|co|company|est|establishment|ltd|limited|group|the)\b"


def normalise_name(name: str | None) -> str:
    if not name:
        return ""
    text = unicodedata.normalize("NFKC", name).casefold()
    text = re.sub(r"ذ\.?\s*م\.?\s*م", " ", text)          # Arabic "LLC"
    text = re.sub(SUFFIXES, " ", text)
    text = re.sub(r"[^\w\u0600-\u06ff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def digits(value: str | None) -> str:
    return "".join(ch for ch in (value or "") if ch.isdigit())


def build_index(suppliers: list[dict], aliases: list[dict]) -> list[tuple[str, str]]:
    """[(normalised name, supplier_id)] for English, Arabic names and aliases of active suppliers."""
    active = {s["supplier_id"] for s in suppliers if s.get("is_active", True)}
    idx = []
    for s in suppliers:
        if s["supplier_id"] in active:
            for n in (s.get("name_en"), s.get("name_ar")):
                if n:
                    idx.append((normalise_name(n), s["supplier_id"]))
    for a in aliases:
        if a["supplier_id"] in active:
            idx.append((normalise_name(a["alias"]), a["supplier_id"]))
    return [(n, sid) for n, sid in idx if n]


def candidates(name: str | None, index: list[tuple[str, str]], limit: int = 5) -> list[dict]:
    """Closest suppliers by spelling, best first: [{supplier_id, score}]."""
    target = normalise_name(name)
    if not target:
        return []
    best: dict[str, float] = {}
    for n, sid in index:
        score = 1.0 if n == target else difflib.SequenceMatcher(None, target, n).ratio()
        if target in n or n in target:
            score = max(score, 0.9 if min(len(n), len(target)) >= 6 else score)
        best[sid] = max(best.get(sid, 0.0), score)
    ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    return [{"supplier_id": sid, "score": round(sc, 3)} for sid, sc in ranked]


def find_candidates(name: str | None, name_ar: str | None, trn: str | None, suppliers: list[dict], index,
                    limit: int = 6) -> list[dict]:
    """Data access only: suppliers that could be the issuer, with the facts the model needs to decide.
    [{supplier_id, name_en, name_ar, trn, trn_matches, spelling_score}]"""
    by_id = {s["supplier_id"]: s for s in suppliers if s.get("is_active", True)}
    t = digits(trn)
    scores: dict[str, float] = {}
    for c in candidates(name, index, limit) + candidates(name_ar, index, limit):
        scores[c["supplier_id"]] = max(scores.get(c["supplier_id"], 0.0), c["score"])
    if len(t) == 15:
        for s in by_id.values():
            if s["trn"] == t:
                scores.setdefault(s["supplier_id"], 0.0)
    ranked = sorted(scores.items(), key=lambda kv: (by_id.get(kv[0], {}).get("trn") == t, kv[1]), reverse=True)[:limit]
    return [{"supplier_id": sid, "name_en": by_id[sid]["name_en"], "name_ar": by_id[sid].get("name_ar"),
             "trn": by_id[sid]["trn"], "trn_matches": len(t) == 15 and by_id[sid]["trn"] == t, "spelling_score": sc}
            for sid, sc in ranked if sid in by_id and (sc >= 0.5 or (len(t) == 15 and by_id[sid]["trn"] == t))]


def check_choice(answer: dict, cands: list[dict]) -> list[str]:
    """Validator for the model's supplier choice."""
    sid = answer.get("supplier_id")
    ids = {c["supplier_id"] for c in cands}
    problems = []
    if sid is not None and sid not in ids:
        problems.append(f"{sid} is not one of the candidates")
    trn_hits = [c["supplier_id"] for c in cands if c["trn_matches"]]
    if trn_hits and sid not in (None, trn_hits[0]) and float(answer.get("confidence", 0)) > 0.85:
        problems.append(f"the printed TRN belongs to {trn_hits[0]}; choosing {sid} needs a clear reason and a "
                        "confidence of 0.85 or less")
    if sid is not None and answer.get("same_company") is None:
        problems.append("same_company must be true or false when a supplier is chosen")
    if sid is None and answer.get("same_company") is not None:
        problems.append("same_company must be null when no supplier is chosen")
    return problems


NAME_FLOOR = 0.4   # below this spelling score (and no alias) a TRN match alone never passes as the same company


def name_concern(answer: dict, cands: list[dict]) -> str | None:
    """Code's own guard on the name: the model said the names differ, or the TRN matches but the name is far
    from every spelling on file. Returns the reason, or None."""
    sid = answer.get("supplier_id")
    c = next((c for c in cands if c["supplier_id"] == sid), None)
    if c is None:
        return None
    if answer.get("same_company") is False:
        return "the printed name is a different business name from the supplier on file"
    if c["trn_matches"] and c["spelling_score"] < NAME_FLOOR:
        return f"the TRN matches but the printed name is far from every known spelling (score {c['spelling_score']:.2f})"
    return None
