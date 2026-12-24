"""Test de charge HTTP réel de GET /recommend/{user_id} (exigence S3.1 : P95 < 100 ms).

- Interroge un serveur en marche (uvicorn ou Docker), via de vraies connexions HTTP concurrentes.
- N'utilise QUE des agents synthétiques (is_synthetic = 1) et un jeton administrateur : les appels
  administrateur ne sont jamais journalisés comme expositions → aucune donnée terrain TN/TA n'est touchée.
- Une part des requêtes invalide le cache (paramètre λ variable) pour mesurer aussi le calcul complet.

Usage :
  python scripts/load_test.py --base http://localhost:8000 --admin-password "$ADMIN_PASSWORD" \
         --requests 2000 --concurrency 16 [--report artifacts/load_test_report.json]
"""
import argparse
import json
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def call(base, path, token=None, method="GET", body=None):
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
        return (time.perf_counter() - t0) * 1000, r.status, json.loads(data or b"null"), float(r.headers.get("X-Response-Time-ms", "nan"))


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--admin-password", required=True)
    ap.add_argument("--requests", type=int, default=2000)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--uncached-share", type=float, default=0.3)
    ap.add_argument("--report", default=None)
    a = ap.parse_args()

    _, _, tok, _ = call(a.base, "/auth/admin", method="POST", body={"password": a.admin_password})
    token = tok["token"]
    _, _, logs, _ = call(a.base, "/admin/logs?source=synthetic&kind=exposures&limit=500", token)
    ids = sorted({r["pseudo_id"] for r in logs["rows"]})
    created = False
    if not ids:
        print("Aucun agent synthétique : génération de 30 agents (purgeables depuis l'observatoire)…")
        call(a.base, "/admin/simulate", token, "POST", {"n_users": 30, "days": 5, "seed": 11})
        created = True
        _, _, logs, _ = call(a.base, "/admin/logs?source=synthetic&kind=exposures&limit=500", token)
        ids = sorted({r["pseudo_id"] for r in logs["rows"]})
    print(f"{len(ids)} agents synthétiques · {a.requests} requêtes · {a.concurrency} connexions concurrentes")

    lams = [0.7] + [round(0.05 * i, 2) for i in range(0, 20)]

    def one(i):
        uid = ids[i % len(ids)]
        lam = lams[1 + i % 20] if (i % 100) < a.uncached_share * 100 else 0.7
        rt, status, body, server = call(a.base, f"/recommend/{uid}?k=10&lam={lam}", token)
        return rt, status, bool(body.get("cache_hit")), server

    for i in range(min(50, a.requests)):  # chauffe
        one(i)
    t0 = time.perf_counter()
    with ThreadPoolExecutor(a.concurrency) as ex:
        res = list(ex.map(one, range(a.requests)))
    dur = time.perf_counter() - t0
    rt = [r[0] for r in res]
    srv = [r[3] for r in res]
    unc = [r[0] for r in res if not r[2]]
    errors = sum(r[1] != 200 for r in res)
    out = {
        "base": a.base, "requests": a.requests, "concurrency": a.concurrency, "duration_s": round(dur, 2),
        "throughput_rps": round(a.requests / dur, 1), "errors": errors,
        "roundtrip_ms": {"mean": round(statistics.mean(rt), 2), "p50": round(pct(rt, 50), 2), "p95": round(pct(rt, 95), 2),
                         "p99": round(pct(rt, 99), 2), "max": round(max(rt), 2)},
        "server_ms": {"mean": round(statistics.mean(srv), 2), "p95": round(pct(srv, 95), 2)},
        "uncached": {"n": len(unc), "p95_ms": round(pct(unc, 95), 2) if unc else None},
        "target_ms": 100, "synthetic_agents_created": created,
    }
    out["verdict"] = "PASS" if out["roundtrip_ms"]["p95"] < 100 and errors == 0 else "FAIL"
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, ensure_ascii=False)
    raise SystemExit(0 if out["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
