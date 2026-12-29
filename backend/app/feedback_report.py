"""Feedback et qualité des ressources : consultation en LECTURE SEULE des retours réellement enregistrés.

La base est ouverte avec `mode=ro` (SQLite refuse alors toute écriture) et seule la table `events` est lue :
aucune donnée, ni l'ETL, ni le moteur ne sont touchés.

Règles de calcul (affichées telles quelles dans l'administration) :
- note moyenne : dernière note donnée par chaque étudiant à la ressource (changer d'avis ne compte pas double) ;
- « Utile » / « Pas utile » : dernier vote de chaque étudiant ;
- score moyen des mini-quiz : moyenne de toutes les tentatives (0 à 100) ;
- retours : nombre total d'enregistrements de note, de vote et de quiz, changements d'avis compris.
"""
import sqlite3
from pathlib import Path

from .config import DB_PATH

FEEDBACK_TYPES = ("rate", "useful", "not_useful", "quiz_submit")

SQL = """
WITH f AS (
  SELECT pseudo_id, item_id, event_type, value, ts, id,
         CASE WHEN event_type IN ('useful','not_useful') THEN 'vote' ELSE event_type END AS kind
  FROM events WHERE is_synthetic = ? AND event_type IN ('rate','useful','not_useful','quiz_submit')
), last AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY pseudo_id, item_id, kind ORDER BY ts DESC, id DESC) AS rn FROM f
)
SELECT item_id,
  (SELECT COUNT(*) FROM f f2 WHERE f2.item_id = l.item_id)                                   AS feedback_total,
  AVG(CASE WHEN kind = 'rate' AND rn = 1 THEN value END)                                     AS rating_avg,
  SUM(kind = 'rate' AND rn = 1)                                                              AS rating_n,
  SUM(event_type = 'useful' AND rn = 1)                                                      AS useful_n,
  SUM(event_type = 'not_useful' AND rn = 1)                                                  AS not_useful_n,
  (SELECT AVG(value) FROM f f3 WHERE f3.item_id = l.item_id AND f3.kind = 'quiz_submit')     AS quiz_avg,
  (SELECT COUNT(*) FROM f f4 WHERE f4.item_id = l.item_id AND f4.kind = 'quiz_submit')       AS quiz_n,
  COUNT(DISTINCT pseudo_id)                                                                  AS students
FROM last l GROUP BY item_id
"""


def feedback_by_resource(synthetic: bool, titles: dict):
    con = sqlite3.connect(f"file:{Path(DB_PATH).resolve()}?mode=ro", uri=True, timeout=10)
    try:
        con.row_factory = sqlite3.Row
        rows = [dict(r) for r in con.execute(SQL, (1 if synthetic else 0,))]
    finally:
        con.close()
    for r in rows:
        votes = (r["useful_n"] or 0) + (r["not_useful_n"] or 0)
        r["votes_n"] = votes
        r["useful_pct"] = round(100 * r["useful_n"] / votes, 1) if votes else None
        r["not_useful_pct"] = round(100 * r["not_useful_n"] / votes, 1) if votes else None
        r["rating_avg"] = round(r["rating_avg"], 2) if r["rating_avg"] is not None else None
        r["quiz_avg"] = round(r["quiz_avg"], 1) if r["quiz_avg"] is not None else None
        t = titles.get(r["item_id"])
        r["title"], r["in_catalog"] = (t["title"], True) if t else (f"Ressource {r['item_id']} (retirée du catalogue)", False)
        r["type"] = t.get("format") if t else None
    rows.sort(key=lambda r: (-r["feedback_total"], r["title"]))
    return rows
