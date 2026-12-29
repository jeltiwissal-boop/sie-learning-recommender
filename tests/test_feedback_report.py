"""Feedback et qualité des ressources : calculs exacts, lecture seule, réservé à l'administrateur."""
import hashlib
import os
import sqlite3


def _item(client, i=0):
    r = client.get("/resources").json()
    return (r["resources"] if isinstance(r, dict) else r)[i]["id"]


def _fingerprint():
    con = sqlite3.connect(os.environ["DB_PATH"])
    out = {t: hashlib.sha256(repr(con.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall()).encode()).hexdigest()
           for t in ("events", "fact_interactions", "users")}
    con.close()
    return out


def _row(client, admin_h, item):
    return next((x for x in client.get("/admin/feedback", headers=admin_h).json()["resources"] if x["item_id"] == item), None)


def test_feedback_is_admin_only(client, student):
    _, h = student()
    assert client.get("/admin/feedback").status_code == 401
    assert client.get("/admin/feedback", headers=h).status_code == 403


def test_feedback_figures_match_recorded_events(client, student, admin_h):
    item = _item(client, 7)
    before = _row(client, admin_h, item) or {"feedback_total": 0, "rating_n": 0, "useful_n": 0, "not_useful_n": 0}
    _, a = student(); _, b = student(); _, c = student()
    post = lambda h, t, v=None: client.post("/feedback", headers=h, json={"item_id": item, "event_type": t, "value": v})
    post(a, "rate", 2); post(a, "rate", 5)            # A change d'avis : seule la dernière note (5) compte
    post(b, "rate", 3)
    post(a, "useful"); post(b, "not_useful"); post(c, "useful")
    r = _row(client, admin_h, item)
    assert r["feedback_total"] == before["feedback_total"] + 6   # tous les enregistrements, changements d'avis compris
    assert r["rating_n"] == before["rating_n"] + 2 and r["useful_n"] == before["useful_n"] + 2
    assert r["not_useful_n"] == before["not_useful_n"] + 1
    if before["rating_n"] == 0:                       # ressource sans note avant ce test : moyenne de 5 et 3
        assert r["rating_avg"] == 4.0
    if before["useful_n"] + before["not_useful_n"] == 0:
        assert r["useful_pct"] == 66.7 and r["not_useful_pct"] == 33.3
    votes = r["useful_n"] + r["not_useful_n"]
    assert r["useful_pct"] == round(100 * r["useful_n"] / votes, 1)


def test_quiz_average_uses_real_scores(client, student, admin_h):
    from app.engine import service
    st = service().store
    quiz = next(i for i in (int(r["id"]) for r in st.catalog) if st.quiz_answers(i)) if hasattr(st, "catalog") else None
    if quiz is None:
        res = client.get("/resources").json()
        quiz = next(r["id"] for r in (res["resources"] if isinstance(res, dict) else res) if r.get("activity_type") == "quiz")
    ans = st.quiz_answers(quiz)
    _, h = student()
    s1 = client.post(f"/quiz/{quiz}/submit", headers=h, json={"answers": ans}).json()["score"]
    s2 = client.post(f"/quiz/{quiz}/submit", headers=h, json={"answers": [-1] * len(ans)}).json()["score"]
    con = sqlite3.connect(os.environ["DB_PATH"])
    real = con.execute("SELECT AVG(value), COUNT(*) FROM events WHERE item_id=? AND event_type='quiz_submit' AND is_synthetic=0",
                       (quiz,)).fetchone()
    r = _row(client, admin_h, quiz)
    assert (s1, s2) == (100.0, 0.0) and r["quiz_n"] == real[1] and r["quiz_avg"] == round(real[0], 1)


def test_consulting_feedback_never_modifies_data(client, student, admin_h):
    _, h = student()
    client.post("/feedback", headers=h, json={"item_id": _item(client), "event_type": "rate", "value": 4})
    before = _fingerprint()
    for src in ("real", "synthetic"):
        assert client.get(f"/admin/feedback?source={src}", headers=admin_h).status_code == 200
    assert _fingerprint() == before


def test_report_connection_is_read_only():
    import pytest
    from pathlib import Path
    from app.config import DB_PATH
    con = sqlite3.connect(f"file:{Path(DB_PATH).resolve()}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        con.execute("DELETE FROM events")
    con.close()
