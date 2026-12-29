"""Espace étudiant : consentement (Loi 09-08), inscription pseudonymisée, onboarding, quiz, historique, droits."""
import json
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import db
from ..config import ADMIN_PASSWORD, LOI_SPEC, POLICY_VERSION
from ..deps import admin as admin_auth, current_user
from ..engine import service
from ..feature_store import iso
from ..monitoring import log_event
from ..security import ab_arm, alias_for, hash_password, make_token, pseudonymize_student_id, verify_password

router = APIRouter()

POLICY = {
    "version": POLICY_VERSION,
    "title": "Consentement éclairé — Loi marocaine n° 09-08",
    "controller": "Binôme M2 SIE (ENS Meknès) — projet académique encadré",
    "purpose": LOI_SPEC["finalite"],
    "retention": LOI_SPEC["duree_conservation"],
    "collected": LOI_SPEC["donnees_collectees_minimales"],
    "never_collected": LOI_SPEC["donnees_exclues_interdites"],
    "rights": LOI_SPEC["droits_garantis"] + ["Droit d'accès : export JSON de toutes tes données à tout moment"],
    "ab_test": "Pour l'évaluation scientifique, les participants sont répartis de façon aléatoire et stable entre "
               "deux variantes du moteur (A : popularité récente, B : hybride). Les deux sont des aides à la navigation ; "
               "aucune n'évalue ni ne note l'étudiant.",
    "display_name": LOI_SPEC["identifiant_visible"],
    "backups": LOI_SPEC["sauvegardes"],
    "authority": "CNDP — Commission nationale de contrôle de la protection des données à caractère personnel",
}


class Consent(BaseModel):
    accepted: bool
    policy_version: str


class Register(BaseModel):
    identifier: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=8, max_length=200)
    consent: Consent
    share_identifier: bool = False  # accord distinct, jamais coché par défaut


class ConsentUpdate(BaseModel):
    policy_version: str
    share_identifier: bool
    identifier: str | None = Field(default=None, max_length=120)


class Login(BaseModel):
    identifier: str
    password: str


class Onboarding(BaseModel):
    cohort: str
    themes: list[str] = Field(min_length=1, max_length=9)
    formats: list[str] = []
    langs: list[str] = []
    level: str | None = None


class Quiz(BaseModel):
    answers: list[int]
    rec_id: str | None = None


# Exclus par la notice : e-mail nominatif, CNE / code Massar / numéro Apogée.
_LOOKS_PERSONAL = re.compile(r"@|^[A-Za-z]?\s*\d[\d\s]{5,}$")


def _displayable(identifier):
    """Identifiant affichable à l'administrateur : ni e-mail ni numéro d'étudiant."""
    v = identifier.strip()
    if _LOOKS_PERSONAL.search(v):
        raise HTTPException(422, "Pour protéger tes données, l'identifiant affiché ne peut être ni un e-mail ni un numéro "
                                 "CNE/Apogée : choisis un prénom ou un pseudo.")
    return v


def _me(u):
    return {"user_id": u["pseudo_id"], "alias": u["alias"], "display_name": u["display_name"], "cohort": u["cohort"],
            "onboarding": json.loads(u["onboarding"]) if u["onboarding"] else None,
            "consent": {"version": u["consent_version"], "ts": u["consent_ts"],
                        "outdated": u["consent_version"] != POLICY_VERSION}, "created_at": u["created_at"]}


@router.get("/policy")
def policy():
    return POLICY


@router.post("/auth/register")
def register(body: Register):
    if not body.consent.accepted or body.consent.policy_version != POLICY_VERSION:
        raise HTTPException(403, "Loi 09-08 : consentement éclairé requis avant tout traitement.")
    shown = _displayable(body.identifier) if body.share_identifier else None
    pid = pseudonymize_student_id(body.identifier)
    if db.q1("SELECT 1 FROM users WHERE pseudo_id=?", (pid,)):
        raise HTTPException(409, "Un compte existe déjà pour cet identifiant")
    h, salt = hash_password(body.password)
    now = iso()
    with db.tx() as c:
        c.execute("INSERT INTO users(pseudo_id,alias,display_name,pwd_hash,pwd_salt,cohort,arm,consent_version,consent_ts,onboarding,is_synthetic,created_at) "
                  "VALUES (?,?,?,?,?,NULL,?,?,?,NULL,0,?)", (pid, alias_for(pid), shown, h, salt, ab_arm(pid), POLICY_VERSION, now, now))
    log_event("register", user=pid, consent_version=POLICY_VERSION, identifier_shared=shown is not None)  # jamais l'identifiant
    u = db.q1("SELECT * FROM users WHERE pseudo_id=?", (pid,))
    return {"token": make_token(pid), "user": _me(u)}


@router.post("/auth/login")
def login(body: Login):
    pid = pseudonymize_student_id(body.identifier)
    u = db.q1("SELECT * FROM users WHERE pseudo_id=?", (pid,))
    if not u or not verify_password(body.password, u["pwd_hash"], u["pwd_salt"]):
        raise HTTPException(401, "Identifiant ou mot de passe incorrect")
    log_event("login", user=pid)
    return {"token": make_token(pid), "user": _me(u)}


class AdminLogin(BaseModel):
    password: str


@router.post("/auth/admin")
def admin_login(body: AdminLogin):
    import hmac
    import secrets
    import time
    from ..config import ADMIN_TOKEN_TTL_H
    if not hmac.compare_digest(body.password.encode(), ADMIN_PASSWORD.encode()):
        log_event("admin_login_failed")
        raise HTTPException(401, "Mot de passe administrateur incorrect")
    jti, exp = secrets.token_urlsafe(18), int(time.time()) + ADMIN_TOKEN_TTL_H * 3600
    with db.tx() as c:
        c.execute("DELETE FROM admin_sessions WHERE exp < ?", (int(time.time()) - 86400,))  # ménage des sessions anciennes
        c.execute("INSERT INTO admin_sessions(jti, created_at, exp) VALUES (?,?,?)", (jti, iso(), exp))
    log_event("admin_login")
    return {"token": make_token("admin", "admin", jti=jti, exp=exp), "expires_at": exp}


@router.get("/auth/admin/session")
def admin_session(a=Depends(admin_auth)):
    """Vérifie, avant tout affichage de l'espace administrateur, que la session est encore valide."""
    return {"valid": True, "expires_at": a["exp"]}


@router.post("/auth/admin/logout")
def admin_logout(a=Depends(admin_auth)):
    """Déconnexion réelle : la session est révoquée côté serveur, le jeton devient inutilisable partout."""
    with db.tx() as c:
        c.execute("UPDATE admin_sessions SET revoked_at=? WHERE jti=?", (iso(), a["jti"]))
    log_event("admin_logout")
    return {"ok": True}


@router.get("/me")
def me(u=Depends(current_user)):
    return _me(u)


@router.post("/me/consent")
def update_consent(body: ConsentUpdate, u=Depends(current_user)):
    """Acceptation de la notice en vigueur et choix d'afficher (ou non) son identifiant à l'administrateur.

    L'identifiant n'est accepté que s'il est bien celui du compte (son HMAC doit donner le pseudonyme de l'étudiant
    connecté) : personne ne peut enregistrer le nom d'un autre. Refuser conserve le pseudonyme et efface tout nom affiché.
    """
    if body.policy_version != POLICY_VERSION:
        raise HTTPException(409, "La notice a changé : recharge la page pour lire la version en vigueur.")
    shown = None
    if body.share_identifier:
        if not body.identifier or pseudonymize_student_id(body.identifier) != u["pseudo_id"]:
            raise HTTPException(403, "Cet identifiant ne correspond pas à ton compte.")
        shown = _displayable(body.identifier)
    with db.tx() as c:
        c.execute("UPDATE users SET display_name=?, consent_version=?, consent_ts=? WHERE pseudo_id=?",
                  (shown, POLICY_VERSION, iso(), u["pseudo_id"]))
    log_event("consent", user=u["pseudo_id"], consent_version=POLICY_VERSION, identifier_shared=shown is not None)
    return _me(db.q1("SELECT * FROM users WHERE pseudo_id=?", (u["pseudo_id"],)))


@router.put("/me/onboarding")
def onboarding(body: Onboarding, u=Depends(current_user)):
    st = service().store
    if body.cohort not in ("TN", "TA"):
        raise HTTPException(422, "Cohorte : TN ou TA")
    bad = [t for t in body.themes if t not in st.themes]
    if bad:
        raise HTTPException(422, f"Thèmes inconnus : {bad}")
    ob = {"themes": body.themes, "formats": body.formats, "langs": body.langs, "level": body.level}
    with db.tx() as c:
        c.execute("UPDATE users SET cohort=?, onboarding=?, state_version=state_version+1 WHERE pseudo_id=?",
                  (body.cohort, json.dumps(ob), u["pseudo_id"]))
    service().invalidate(u["pseudo_id"])
    log_event("onboarding", user=u["pseudo_id"], cohort=body.cohort, themes=body.themes)
    return _me(db.q1("SELECT * FROM users WHERE pseudo_id=?", (u["pseudo_id"],)))


@router.post("/quiz/{item_id}/submit")
def submit_quiz(item_id: int, body: Quiz, u=Depends(current_user)):
    st = service().store
    if item_id not in st.idx:
        raise HTTPException(404, "Quiz inconnu")
    ans = st.quiz_answers(item_id)
    if not ans or len(body.answers) != len(ans):
        raise HTTPException(422, "Nombre de réponses incorrect")
    correct = [int(a == b) for a, b in zip(body.answers, ans)]
    score = round(100 * sum(correct) / len(ans), 1)
    with db.tx() as c:
        c.execute("INSERT INTO events(pseudo_id,item_id,event_type,value,rec_id,ts,is_synthetic) VALUES (?,?,?,?,?,?,?)",
                  (u["pseudo_id"], item_id, "quiz_submit", score, body.rec_id, iso(), u["is_synthetic"]))
        c.execute("UPDATE users SET state_version=state_version+1 WHERE pseudo_id=?", (u["pseudo_id"],))
    service().invalidate(u["pseudo_id"])
    log_event("quiz_submit", user=u["pseudo_id"], item=item_id, score=score)
    return {"score": score, "correct": correct, "solution": ans}


@router.get("/me/history")
def history(u=Depends(current_user)):
    st = service().store
    rows = db.q("SELECT item_id, event_type, value, dwell_sec, ts, rec_id FROM events WHERE pseudo_id=? ORDER BY id DESC LIMIT 500",
                (u["pseudo_id"],))
    for r in rows:
        if r["item_id"] in st.idx:
            res = st.resources[st.idx[r["item_id"]]]
            r.update(title=res["title"], theme=res["theme"], type=res["activity_type"])
    return {"events": rows}


@router.get("/me/progress")
def progress(u=Depends(current_user)):
    st = service().store
    ev = db.q("SELECT item_id, event_type, value, dwell_sec, ts FROM events WHERE pseudo_id=? ORDER BY id", (u["pseudo_id"],))
    per_theme = {t: {"label": lbl, "total": 0, "opened": 0, "completed": 0, "quiz": None, "dwell_sec": 0.0} for t, lbl in st.themes.items()}
    for r in st.resources:
        per_theme[r["theme"]]["total"] += 1
    opened, done, quiz = set(), set(), []
    ratings = []
    for e in ev:
        if e["item_id"] not in st.idx:
            continue
        th = st.resources[st.idx[e["item_id"]]]["theme"]
        if e["event_type"] == "open":
            opened.add(e["item_id"])
        elif e["event_type"] in ("complete", "quiz_submit"):
            done.add(e["item_id"])
            opened.add(e["item_id"])
        if e["event_type"] == "quiz_submit":
            quiz.append({"item_id": e["item_id"], "theme": th, "score": e["value"], "ts": e["ts"]})
            per_theme[th]["quiz"] = e["value"]
        if e["event_type"] == "close":
            per_theme[th]["dwell_sec"] += e["dwell_sec"] or 0
        if e["event_type"] == "rate":
            ratings.append(e["value"])
    for i in opened:
        per_theme[st.resources[st.idx[i]]["theme"]]["opened"] += 1
    for i in done:
        per_theme[st.resources[st.idx[i]]["theme"]]["completed"] += 1
    days = sorted({e["ts"][:10] for e in ev})
    return {"themes": per_theme, "opened": len(opened), "completed": len(done), "quiz": quiz,
            "dwell_min": round(sum(t["dwell_sec"] for t in per_theme.values()) / 60, 1),
            "ratings": len(ratings), "active_days": len(days), "catalog_size": st.n,
            "themes_explored": sum(1 for t in per_theme.values() if t["opened"])}


@router.get("/me/export")
def export(u=Depends(current_user)):
    """Droit d'accès : toutes les données détenues sur l'étudiant (pseudonymisées)."""
    pid = u["pseudo_id"]
    return {"exported_at": iso(), "policy_version": u["consent_version"], "profile": _me(u),
            "ab_arm": u["arm"],
            "events": db.q("SELECT item_id,event_type,value,dwell_sec,rec_id,rank,ts FROM events WHERE pseudo_id=?", (pid,)),
            "recommendations": db.q("SELECT rec_id,arm,lam,k,model_version,ts FROM rec_requests WHERE pseudo_id=?", (pid,)),
            "exposures": db.q("SELECT rec_id,item_id,rank,score,ts FROM exposures WHERE pseudo_id=?", (pid,))}


def _erase(pid, keep_account):
    tables = ["events", "exposures", "rec_requests", "fact_interactions"] + ([] if keep_account else ["users"])
    n = 0
    with db.tx() as c:
        for t in tables:
            n += c.execute(f"DELETE FROM {t} WHERE pseudo_id=?", (pid,)).rowcount
        if keep_account:
            c.execute("UPDATE users SET state_version=state_version+1 WHERE pseudo_id=?", (pid,))
        c.execute("INSERT INTO erasure_log(ts,scope,rows_deleted) VALUES (?,?,?)",
                  (iso(), "history" if keep_account else "account", n))
    service().invalidate(pid)
    log_event("erasure", scope="history" if keep_account else "account", rows=n)  # sans pseudonyme : trace minimale
    return n


@router.post("/me/reset-history")
def reset_history(u=Depends(current_user)):
    return {"status": "erased", "rows_deleted": _erase(u["pseudo_id"], keep_account=True)}


@router.delete("/me")
def delete_account(u=Depends(current_user)):
    return {"status": "account_deleted", "rows_deleted": _erase(u["pseudo_id"], keep_account=False)}
