"""S3.4/S3.5 : ETL, versions, simulation séparée du réel, métriques du tableau de bord."""
import sqlite3
import os


def test_simulation_is_separated_from_real(client, admin_h, student):
    uid, h = student()
    client.get(f"/recommend/{uid}", headers=h)
    real0 = client.get("/admin/overview", headers=admin_h, params={"source": "real"}).json()
    s = client.post("/admin/simulate", headers=admin_h, json={"n_users": 12, "days": 6, "seed": 3}).json()
    assert s["synthetic_users"] == 12 and s["synthetic_events"] > 0
    real1 = client.get("/admin/overview", headers=admin_h, params={"source": "real"}).json()
    syn = client.get("/admin/overview", headers=admin_h, params={"source": "synthetic"}).json()
    assert real1["participants"] == real0["participants"] and real1["interactions"] == real0["interactions"]
    assert syn["participants"] == 12
    con = sqlite3.connect(os.environ["DB_PATH"])
    assert con.execute("SELECT COUNT(*) FROM users WHERE is_synthetic=1 AND pseudo_id NOT LIKE 'sim_%'").fetchone()[0] == 0


def test_admin_calls_do_not_create_exposures(client, admin_h, student):
    uid, _ = student()
    con = sqlite3.connect(os.environ["DB_PATH"])
    n0 = con.execute("SELECT COUNT(*) FROM exposures WHERE pseudo_id=?", (uid,)).fetchone()[0]
    client.get(f"/recommend/{uid}", headers=admin_h)
    assert con.execute("SELECT COUNT(*) FROM exposures WHERE pseudo_id=?", (uid,)).fetchone()[0] == n0


def test_etl_versions_and_rollback(client, admin_h):
    r1 = client.post("/admin/etl/run", headers=admin_h, json={"include_synthetic": False}).json()
    assert r1["status"] == "success" and r1["model_version"].startswith("m2sie_v")
    r2 = client.post("/admin/etl/run", headers=admin_h, json={"include_synthetic": True}).json()
    st = client.get("/admin/etl", headers=admin_h).json()
    # S4.3 : une version n'est activée que si le backtest ne la rejette pas
    assert st["active"] == (r2["model_version"] if r2["promoted"] else r1["model_version"] if r1["promoted"] else st["active"])
    assert r2["validation"]["decision"] in ("validée", "rejetée", "promue sans validation")
    trained = {v["version"]: v["trained_on"] for v in st["versions"]}
    assert "simul" not in trained[r1["model_version"]] and "simul" in trained[r2["model_version"]]
    assert st["warehouse"]["fact_interactions"] > 0
    client.post("/admin/model/activate", headers=admin_h, json={"version": r1["model_version"]})
    assert client.get("/health").json()["model_version"] == r1["model_version"]


def test_dashboard_endpoints_return_metrics(client, admin_h):
    for src in ("real", "synthetic"):
        for ep in ("overview", "performance", "impact", "abtest", "drift", "metrics"):
            r = client.get(f"/admin/{ep}", headers=admin_h, params={"source": src})
            assert r.status_code == 200, (ep, src, r.text[:200])
    perf = client.get("/admin/performance", headers=admin_h, params={"source": "synthetic"}).json()
    assert perf["online"]["n_lists"] > 0
    ab = client.get("/admin/abtest", headers=admin_h, params={"source": "synthetic"}).json()
    assert ab["n"]["A"] + ab["n"]["B"] > 0 and ab["metrics"]
    for lam in (0.0, 0.7, 1.0):
        m = client.get("/admin/mmr", headers=admin_h, params={"lam": lam, "source": "synthetic"}).json()
        assert m["n_users"] > 0
        if lam == 1.0:
            assert m["overlap_with_lambda1"] == 1.0
    for ep in ("api", "etl", "offline"):
        assert client.get(f"/admin/{ep}", headers=admin_h).status_code == 200
    logs = client.get("/admin/logs", headers=admin_h, params={"kind": "exposures", "source": "synthetic"}).json()
    assert logs["total"] > 0 and {"model_version", "lam", "rank"} <= set(logs["rows"][0])


def test_purge_simulation(client, admin_h):
    client.delete("/admin/simulate", headers=admin_h)
    syn = client.get("/admin/overview", headers=admin_h, params={"source": "synthetic"}).json()
    assert syn["participants"] == 0 and syn["interactions"] == 0


def test_retrain_validation_protocol(client, admin_h):
    """S4.3 : backtest temporel, vérité = consultations spontanées, version rejetée enregistrée mais non activée."""
    client.post("/admin/simulate", headers=admin_h, json={"n_users": 20, "days": 10, "seed": 11})
    before = client.get("/health").json()["model_version"]
    r = client.post("/admin/etl/run", headers=admin_h, json={"include_synthetic": True}).json()
    v = r["validation"]
    assert v["truth"].startswith("consultations spontanées") and v["n_rec_driven_excluded"] > 0
    assert set(v) >= {"cut_day", "n_eval_users", "decision", "reason", "parent_leak"}
    if v["n_eval_users"] >= v["min_eval_users"]:
        assert set(v["metrics"]) == {"candidat", "parent", "v0"} and len(v["ic95_vs_v0"]) == 2
    active = client.get("/health").json()["model_version"]
    assert active == (r["model_version"] if r["promoted"] else before)
    ver = {x["version"]: x for x in client.get("/admin/etl", headers=admin_h).json()["versions"]}
    assert ver[r["model_version"]]["validation"]["decision"] == v["decision"]
    assert bool(ver[r["model_version"]]["active"]) == r["promoted"]


def test_retrain_without_evaluable_users_is_flagged(client, admin_h):
    r = client.post("/admin/etl/run", headers=admin_h, json={"include_synthetic": False}).json()
    v = r["validation"]
    if v["n_eval_users"] < v["min_eval_users"]:
        assert v["decision"] == "promue sans validation" and r["promoted"]


def test_pulse_changes_with_new_data(client, admin_h, student):
    """S4.1 : l'empreinte temps réel change dès qu'une interaction arrive."""
    p0 = client.get("/admin/pulse", headers=admin_h, params={"source": "real"}).json()
    uid, h = student()
    rec = client.get(f"/recommend/{uid}", headers=h).json()
    item = rec["recommendations"][0]["item_id"]
    client.post("/feedback", headers=h, json={"item_id": item, "event_type": "open", "rec_id": rec["rec_id"], "rank": 1})
    p1 = client.get("/admin/pulse", headers=admin_h, params={"source": "real"}).json()
    assert p1["fingerprint"] != p0["fingerprint"] and p1["events_last_5min"] >= 1


def test_ab_and_fairness_inference(client, admin_h):
    """S4.2 : Holm, IC bootstrap, effet minimal détectable, effet par cohorte ; équité avec IC et permutation."""
    client.post("/admin/simulate", headers=admin_h, json={"n_users": 16, "days": 5, "seed": 5})
    ab = client.get("/admin/abtest", headers=admin_h, params={"source": "synthetic"}).json()
    assert ab["metrics"] and "why_not_bandit" in ab
    for m in ab["metrics"]:
        assert {"p_holm", "diff_ic95", "mde_d"} <= set(m)
        if m["p"] is not None:
            assert m["p_holm"] >= m["p"]
    assert {r["cohort"] for r in ab["by_cohort"]} <= {"TN", "TA"}
    f = client.get("/admin/impact", headers=admin_h, params={"source": "synthetic"}).json()["fairness"]
    assert f["unit"] == "étudiant"
    t = f["tests"].get("longtail")
    assert t is not None and (t["gap"] is None or (0 < t["p_perm"] <= 1 and t["ic95"][0] <= t["gap"] <= t["ic95"][1]))


def test_model_version_survives_ephemeral_disk(client, admin_h):
    """Render (disque éphémère) : si le fichier artifacts/live/<version>.json disparaît, la copie en base le restitue."""
    from app.config import LIVE_DIR
    from app.feature_store import Snapshot
    from app.engine import service
    r = client.post("/admin/etl/run", headers=admin_h, json={"include_synthetic": True})
    assert r.status_code == 200, r.text
    ver = r.json()["model_version"]
    p = LIVE_DIR / f"{ver}.json"
    original = p.read_text(encoding="utf-8")
    p.unlink()
    snap = Snapshot.load(ver, service().store.n)
    assert snap.version == ver
    assert p.exists() and p.read_text(encoding="utf-8") == original
