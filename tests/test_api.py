"""Contrat de l'API REST (S3.1) : endpoints, exclusion des ressources vues, explications, cache, feedback."""


def test_health(client):
    r = client.get("/health").json()
    assert r["status"] == "ok" and r["db"] == "ok"
    assert r["weights"] == [0.0, 0.25, 0.75] and r["lambda"] == 0.7 and r["eta"] == 0.0  # hyperparamètres du notebook


def test_resources_and_filters(client):
    r = client.get("/resources").json()
    assert len(r["resources"]) == r["count"] >= 40
    assert all("quiz" not in x for x in r["resources"])  # questions servies seulement à l'ouverture
    q = next(x for x in r["resources"] if x["n_questions"])
    one = client.get(f"/resources/{q['id']}").json()
    assert one["quiz"] and all("answer" not in qq for qq in one["quiz"])  # réponses jamais exposées
    th = client.get("/resources", params={"theme": "causal"}).json()["resources"]
    assert th and all(x["theme"] == "causal" for x in th)


def test_recommend_requires_auth_and_ownership(client, student):
    uid, h = student()
    other, _ = student()
    assert client.get(f"/recommend/{uid}").status_code == 401
    assert client.get(f"/recommend/{other}", headers=h).status_code == 403


def test_recommend_shape_and_explanations(client, student):
    uid, h = student()
    r = client.get(f"/recommend/{uid}", headers=h, params={"k": 10})
    assert r.status_code == 200
    d = r.json()
    recs = d["recommendations"]
    assert len(recs) == 10 and [x["rank"] for x in recs] == list(range(1, 11))
    assert len({x["item_id"] for x in recs}) == 10
    assert d["arm"] in ("A", "B") and d["cold_start"] is True
    for x in recs:
        assert x["student_explanation"].endswith(".")
        tv = x["teacher_view"]
        assert tv["contrib_NCF"] == 0.0 and tv["causal_term"] == 0.0  # w_NCF = 0 et η = 0, comme validé hors ligne
        assert "non validée" in tv["att_type"] or tv["att_type"] == "aucune"


def test_consulted_resources_are_excluded(client, student):
    uid, h = student()
    first = client.get(f"/recommend/{uid}", headers=h).json()["recommendations"]
    seen = [first[0]["item_id"], first[1]["item_id"]]
    for i in seen:
        assert client.post("/feedback", headers=h, json={"item_id": i, "event_type": "open", "rec_id": None}).status_code == 200
    bad = first[2]["item_id"]
    client.post("/feedback", headers=h, json={"item_id": bad, "event_type": "not_useful"})
    again = client.get(f"/recommend/{uid}", headers=h).json()
    ids = {x["item_id"] for x in again["recommendations"]}
    assert not ids & set(seen + [bad])
    assert again["cold_start"] is False


def test_feedback_validation(client, student):
    uid, h = student()
    assert client.post("/feedback", headers=h, json={"item_id": 900001, "event_type": "rate", "value": 7}).status_code == 422
    assert client.post("/feedback", headers=h, json={"item_id": 900001, "event_type": "hack"}).status_code == 422
    assert client.post("/feedback", headers=h, json={"item_id": 1, "event_type": "open"}).status_code == 404
    assert client.post("/feedback", headers=h, json={"item_id": 900001, "event_type": "rate", "value": 4}).status_code == 200


def test_topk_cache_and_invalidation(client, student):
    uid, h = student()
    a = client.get(f"/recommend/{uid}", headers=h).json()
    b = client.get(f"/recommend/{uid}", headers=h).json()
    assert a["cache_hit"] is False and b["cache_hit"] is True
    assert [x["item_id"] for x in a["recommendations"]] == [x["item_id"] for x in b["recommendations"]]
    client.post("/feedback", headers=h, json={"item_id": a["recommendations"][0]["item_id"], "event_type": "open"})
    c = client.get(f"/recommend/{uid}", headers=h).json()
    assert c["cache_hit"] is False


def test_quiz_scoring(client, student):
    uid, h = student()
    quiz = next(x for x in client.get("/resources").json()["resources"] if x["n_questions"])
    r = client.post(f"/quiz/{quiz['id']}/submit", headers=h, json={"answers": [0] * quiz["n_questions"]})
    assert r.status_code == 200
    d = r.json()
    assert 0 <= d["score"] <= 100 and len(d["solution"]) == quiz["n_questions"]


def test_oulad_replay_is_explicit_when_artifacts_missing(client, admin_h):
    h = client.get("/health").json()
    r = client.get("/recommend/oulad-0", headers=admin_h)
    if h["oulad_artifacts"] == "missing":
        assert r.status_code == 503  # jamais de faux moteur de substitution
    else:
        assert r.status_code == 200 and len(r.json()["recommendations"]) == 10
