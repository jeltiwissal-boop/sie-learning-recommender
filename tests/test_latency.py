"""Exigence S3.1 : P95 < 100 ms sur /recommend, mesuré de bout en bout (client HTTP en processus)."""
import time

import numpy as np


def test_recommend_p95_under_100ms(client, student):
    users = [student(cohort=("TN", "TA")[i % 2]) for i in range(20)]
    for uid, h in users:  # chauffe
        client.get(f"/recommend/{uid}", headers=h)
    ts_cold, ts_all = [], []
    for rep in range(15):
        for uid, h in users:
            if rep % 3 == 0:  # invalide le cache : mesure aussi le calcul complet
                client.post("/feedback", headers=h, json={"item_id": 900001 + (rep % 40), "event_type": "rate", "value": 3})
            t0 = time.perf_counter()
            r = client.get(f"/recommend/{uid}", headers=h)
            dt = (time.perf_counter() - t0) * 1000
            assert r.status_code == 200
            ts_all.append(dt)
            if not r.json()["cache_hit"]:
                ts_cold.append(dt)
    p95, p95_cold = np.percentile(ts_all, 95), np.percentile(ts_cold, 95)
    print(f"\n/recommend : n={len(ts_all)} moyenne={np.mean(ts_all):.2f} ms P95={p95:.2f} ms | sans cache P95={p95_cold:.2f} ms (n={len(ts_cold)})")
    assert p95 < 100 and p95_cold < 100


def test_server_side_latency_is_reported(client, admin_h):
    time.sleep(2.5)  # vidage périodique du tampon de latences
    api = client.get("/admin/api", headers=admin_h).json()
    rec = api["recommend"]
    assert rec["n"] > 0 and rec["p95_ms"] < 100
