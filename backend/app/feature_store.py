"""Feature Store versionné.

- Descripteurs des ressources : document TF-IDF construit EXACTEMENT comme dans le notebook (§6.1 :
  « type_{activity_type} wk_{tranche de 2 semaines} », token_pattern [^ ]+, normalisation L2), étendu aux
  jetons de thème et de langue : le notebook omettait les jetons de module parce qu'ils étaient constants au
  sein d'un cours OULAD ; le catalogue M2 SIE mêle plusieurs thèmes et trois langues dans un même cours.
- Profils utilisateurs (préférences d'onboarding, cohorte) et séquences récentes : lus en ligne depuis la base.
- Instantané hors ligne (popularités, seuils du piège du clic) : produit par l'ETL, versionné (m2sie_vN).
"""
import hashlib
import json
import math
import time
from datetime import datetime, timezone

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from . import db
from .config import CATALOG_PATH, LIVE_DIR, MODEL_CFG

TYPE_FR = {"oucontent": "Cours", "resource": "Document", "subpage": "Fiche de synthèse", "url": "Lien externe",
           "forumng": "Forum", "quiz": "Mini-quiz", "homepage": "Page d'accueil", "ouwiki": "Wiki",
           "glossary": "Glossaire"}
FORMAT_TO_TYPE = {"cours": "oucontent", "documents": "resource", "liens": "url", "fiches": "subpage", "quiz": "quiz"}
CONSULT_EVENTS = ("open", "complete", "quiz_submit", "rate")


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt=None):
    return (dt or now_utc()).isoformat(timespec="seconds")


def parse_ts(s):
    return datetime.fromisoformat(s)


_BASE_IDS = None


def base_catalog_ids():
    """Identifiants du catalogue livré (fichier) : ordre de référence des instantanés antérieurs à `item_ids`."""
    global _BASE_IDS
    if _BASE_IDS is None:
        with open(CATALOG_PATH, encoding="utf-8") as f:
            _BASE_IDS = sorted(int(r["id"]) for r in json.load(f)["resources"])
    return _BASE_IDS


def load_catalog(path=CATALOG_PATH):
    """Catalogue servi : la version modifiée depuis l'espace administrateur (conservée dans la base, donc
    répliquée avec elle) si elle existe, sinon le fichier livré avec le projet."""
    try:
        raw = db.get_setting("catalog_json")
    except Exception:  # base pas encore initialisée (scripts hors ligne)
        raw = None
    if raw:
        return json.loads(raw)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_catalog(cat: dict):
    """Enregistre un catalogue modifié par l'administrateur et signale le changement à tous les workers."""
    rev = int(db.get_setting("catalog_rev", 0) or 0) + 1
    base = str(cat.get("catalog_version", "m2sie_catalog_v1")).split("+")[0]
    cat = {**cat, "catalog_version": f"{base}+admin{rev}"}
    db.set_setting("catalog_json", json.dumps(cat, ensure_ascii=False))
    db.set_setting("catalog_rev", rev)
    return cat


class ItemStore:
    def __init__(self, path=CATALOG_PATH, data=None):
        cat = data or load_catalog(path)
        self.catalog_version = cat["catalog_version"]
        self.course = cat["course"]
        self.themes = cat["themes"]
        res = sorted(cat["resources"], key=lambda r: r["id"])
        self.resources = res
        self.n = len(res)
        self.ids = np.array([r["id"] for r in res], dtype=np.int64)
        self.idx = {int(r["id"]): j for j, r in enumerate(res)}
        self.types = np.array([r["activity_type"] for r in res], dtype=object)
        self.theme_arr = np.array([r["theme"] for r in res], dtype=object)
        self.lang_arr = np.array([r["lang"] for r in res], dtype=object)
        bucket = [str(int(math.floor(r["week"] / 2) * 2)) for r in res]
        self.docs = [f"type_{t} wk_{b} theme_{r['theme']} lang_{r['lang']}" for t, b, r in zip(self.types, bucket, res)]
        self.tf = TfidfVectorizer(token_pattern=r"[^ ]+")
        self.X = normalize(self.tf.fit_transform(self.docs)).toarray().astype(np.float32)
        self.vocab = list(self.tf.get_feature_names_out())
        h = hashlib.sha1(("|".join(self.vocab) + "#" + "|".join(self.docs)).encode()).hexdigest()[:8]
        self.version = f"m2sie_fs_v1-{h}"

    def public(self, j, with_content=False):
        r = dict(self.resources[j])
        quiz = r.pop("quiz", None)
        content = r.pop("content", None)
        r["type_label"] = TYPE_FR.get(r["activity_type"], r["activity_type"])
        r["theme_label"] = self.themes.get(r["theme"], r["theme"])
        r["internal"] = r.get("url") is None
        if with_content:
            r["content"] = content
            if quiz:
                r["quiz"] = [{"q": x["q"], "options": x["options"]} for x in quiz]
        r["n_questions"] = len(quiz) if quiz else 0
        return r

    def quiz_answers(self, item_id):
        q = self.resources[self.idx[item_id]].get("quiz") or []
        return [x["answer"] for x in q]

    def pref_vector(self, onboarding: dict | None):
        """Vecteur des préférences déclarées (questionnaire d'onboarding), dans l'espace TF-IDF du catalogue."""
        if not onboarding:
            return None
        toks = [f"theme_{t}" for t in onboarding.get("themes", [])]
        toks += [f"type_{FORMAT_TO_TYPE.get(t, t)}" for t in onboarding.get("formats", [])]
        toks += [f"lang_{l}" for l in onboarding.get("langs", [])]
        if not toks:
            return None
        v = normalize(self.tf.transform([" ".join(toks)])).toarray().ravel().astype(np.float32)
        return v if np.linalg.norm(v) > 0 else None


class Snapshot:
    """Instantané hors ligne du Feature Store, produit par l'ETL pour une version de modèle."""

    def __init__(self, n, data=None, ids=None):
        """`ids` : identifiants du catalogue servi. Les popularités sont réalignées par identifiant quand le
        catalogue a changé depuis l'entraînement (ressource ajoutée : popularité nulle, donc « nouvel item »)."""
        data = data or {}
        self.version = data.get("version", "m2sie_v0")
        self.pop_course = np.array(data.get("pop_course", [0.0] * n), dtype=np.float64)
        self.pop_recent = np.array(data.get("pop_recent", [0.0] * n), dtype=np.float64)
        self.p75_user_opens = float(data.get("p75_user_opens", float("inf")))
        self.p95_item_opens = float(data.get("p95_item_opens", 10.0))
        self.n_active_users = int(data.get("n_active_users", 0))
        self.trained_on = data.get("trained_on", "aucune interaction")
        self.created = data.get("created")
        src_ids = data.get("item_ids")
        if src_ids is None and len(self.pop_course) == len(base_catalog_ids()):
            src_ids = base_catalog_ids()
        if ids is not None and src_ids is not None and len(src_ids) == len(self.pop_course) \
                and list(map(int, src_ids)) != list(map(int, ids)):
            pos = {int(i): j for j, i in enumerate(src_ids)}
            take = [pos.get(int(i)) for i in ids]
            self.pop_course = np.array([self.pop_course[j] if j is not None else 0.0 for j in take])
            self.pop_recent = np.array([self.pop_recent[j] if j is not None else 0.0 for j in take])
        if len(self.pop_course) != n:  # catalogue modifié sans correspondance possible : on réaligne
            self.pop_course = np.zeros(n)
            self.pop_recent = np.zeros(n)

    @staticmethod
    def load(version, n, ids=None):
        p = LIVE_DIR / f"{version}.json"
        if p.exists():
            return Snapshot(n, json.loads(p.read_text(encoding="utf-8")), ids)
        # Disque éphémère (ex. Render) : le fichier a disparu mais la base (restaurée) en garde une copie.
        try:
            r = db.q1("SELECT snapshot_json FROM model_versions WHERE version=?", (version,))
        except Exception:
            r = None
        if r and r.get("snapshot_json"):
            data = json.loads(r["snapshot_json"])
            try:
                p.write_text(r["snapshot_json"], encoding="utf-8")
            except OSError:
                pass
            return Snapshot(n, data, ids)
        return Snapshot(n)


class UserState:
    """Séquence récente et signaux agrégés d'un utilisateur (lecture en ligne)."""

    def __init__(self, pid, store: ItemStore, before: str | None = None):
        """`before` (ISO) : état reconstruit avec les seuls événements antérieurs (backtest du réentraînement)."""
        self.pid = pid
        if before is None:
            rows = db.q("SELECT item_id, event_type, value, dwell_sec, ts FROM events WHERE pseudo_id=? ORDER BY id", (pid,))
        else:
            rows = db.q("SELECT item_id, event_type, value, dwell_sec, ts FROM events WHERE pseudo_id=? AND ts<? ORDER BY id",
                        (pid, before))
        agg = {}
        quiz_scores = []
        for r in rows:
            j = store.idx.get(int(r["item_id"]))
            if j is None:
                continue
            a = agg.setdefault(j, {"opens": 0, "days": set(), "last": None, "rating": None, "useful": None,
                                   "completed": False, "dwell": 0.0, "consulted": False})
            et = r["event_type"]
            if et in CONSULT_EVENTS:
                a["consulted"] = True
                a["days"].add(r["ts"][:10])
                a["last"] = r["ts"]
            if et == "open":
                a["opens"] += 1
            elif et == "close":
                a["dwell"] += float(r["dwell_sec"] or 0)
            elif et == "complete":
                a["completed"] = True
            elif et == "rate":
                a["rating"] = float(r["value"])
            elif et == "useful":
                a["useful"] = True
            elif et == "not_useful":
                a["useful"] = False
            elif et == "quiz_submit":
                a["completed"] = True
                quiz_scores.append(float(r["value"]))
        self.items = agg
        self.seen = np.array(sorted(j for j, a in agg.items() if a["consulted"] or a["useful"] is False), dtype=np.int64)
        self.total_opens = sum(a["opens"] for a in agg.values())
        self.mean_quiz = float(np.mean(quiz_scores)) if quiz_scores else None
        self.has_history = any(a["consulted"] for a in agg.values())

    def implicit_weights(self, snap: Snapshot, trap_correction=True):
        """Poids implicites du notebook (§5) : w = 1 + ln(1 + min(clics, P95)) ; piège du clic -> w = 1.
        Extension en ligne documentée : modulation par le retour explicite (note/3, utile ×1,5, non utile -> 0)."""
        trap = (trap_correction and self.total_opens > snap.p75_user_opens
                and self.mean_quiz is not None and self.mean_quiz < 55)
        out = {}
        for j, a in self.items.items():
            if not a["consulted"] or a["useful"] is False:
                continue
            clicks = max(a["opens"], 1)
            w = 1.0 + math.log1p(min(clicks, snap.p95_item_opens))
            if trap and len(a["days"]) >= 2:
                w = 1.0
            if a["rating"] is not None:
                w *= a["rating"] / 3.0
            if a["useful"] is True:
                w *= 1.5
            out[j] = (w, a["last"])
        return out, trap


def write_snapshot(data: dict):
    p = LIVE_DIR / f"{data['version']}.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(p)


H_CBF = MODEL_CFG["h_cbf"]
