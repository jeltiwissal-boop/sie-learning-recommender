"""Exécute le VRAI notebook (sans modification) sur OULAD et installe ses artefacts dans la plateforme.

Étapes :
  1. validation du jeu OULAD (ml/validate_oulad.py) — arrêt si erreur bloquante ;
  2. exécution séquentielle de toutes les cellules de code du notebook dans un dossier de travail
     isolé (ml/_run), backend matplotlib non interactif, OULAD_DIR pointant vers les CSV ;
     le notebook contient ses propres assertions (parité module/notebook à 100 %, P95 < 100 ms…) ;
  3. copie des artefacts exportés par la cellule d'export (config.json, items.csv, registrations.csv,
     item_tfidf.npy, ncf_params.npz, pop_*.npy, implicit_weights.npz, last_day.npz,
     causal_estimates.csv, covariates_2014J.csv, recommender.py, offline_summary.json) vers artifacts/ ;
     les fichiers reconstruits précédemment sont sauvegardés dans artifacts/_reconstructed/.

Usage : python ml/build_artifacts.py --oulad-dir data/oulad   (≈ 10–30 min, ~6 Go de RAM)
"""
import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NB = ROOT / "ml" / "Mini_Projet_Recommendation_Final.ipynb"
RUN = ROOT / "ml" / "_run"
ART = ROOT / "artifacts"


def strip_magics(src):
    keep = []
    for line in src.splitlines():
        s = line.lstrip()
        if s.startswith(("!", "%")):
            keep.append(" " * (len(line) - len(s)) + "pass  # magie IPython ignorée : " + s[:60])
        else:
            keep.append(line)
    return "\n".join(keep)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--oulad-dir", default=os.environ.get("OULAD_DIR", str(ROOT / "data" / "oulad")))
    ap.add_argument("--skip-validation", action="store_true")
    a = ap.parse_args()
    oulad = Path(a.oulad_dir).resolve()
    ART.mkdir(exist_ok=True)

    if not a.skip_validation:
        r = subprocess.run([sys.executable, str(ROOT / "ml" / "validate_oulad.py"), "--oulad-dir", str(oulad),
                            "--report", str(ART / "oulad_validation.json")])
        if r.returncode:
            sys.exit("Validation OULAD en échec : voir artifacts/oulad_validation.json")

    nb = json.loads(NB.read_text(encoding="utf-8"))
    cells = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    RUN.mkdir(parents=True, exist_ok=True)
    os.environ["OULAD_DIR"] = str(oulad)
    os.environ["MPLBACKEND"] = "Agg"
    os.chdir(RUN)
    sys.path.insert(0, str(RUN))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.show = lambda *a, **k: plt.close("all")

    ns = {"__name__": "__main__"}
    log = open(RUN / "execution.log", "w", encoding="utf-8")
    t_all = time.time()
    for i, src in enumerate(cells):
        t0 = time.time()
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                exec(compile(strip_magics(src), f"<cellule {i}>", "exec"), ns)
        except Exception:
            log.write(buf.getvalue())
            log.close()
            print(buf.getvalue()[-3000:])
            raise
        out = buf.getvalue()
        log.write(f"\n===== cellule {i} ({time.time() - t0:.1f} s)\n{out}")
        log.flush()
        print(f"cellule {i + 1:>2}/{len(cells)}  {time.time() - t0:6.1f} s  {out.strip().splitlines()[-1][:110] if out.strip() else ''}",
              flush=True)
    log.close()

    # Sauvegarde des variables du notebook exécuté (tables de résultats, dictionnaires, scalaires) pour
    # enrichir offline_summary.json avec des valeurs CALCULÉES par cette exécution (ml/enrich_summary.py).
    import pickle
    import numpy as _np
    import pandas as _pd
    keep = {}
    for k, v in ns.items():
        if k.startswith("_") or callable(v) or type(v).__name__ == "module":
            continue
        if isinstance(v, (_pd.DataFrame, _pd.Series)) and float(_np.sum(v.memory_usage(deep=False))) > 50e6:
            continue
        if isinstance(v, _np.ndarray) and v.nbytes > 50e6:
            continue
        try:
            pickle.dumps(v)
            keep[k] = v
        except Exception:
            pass
    with open(RUN / "namespace.pkl", "wb") as f:
        pickle.dump(keep, f)
    print(f"{len(keep)} variables du notebook sauvegardées dans {RUN / 'namespace.pkl'}")

    produced = RUN / ns.get("ART_DIR", "artifacts")
    backup = ART / "_reconstructed"
    backup.mkdir(exist_ok=True)
    for f in ("config.json", "offline_summary.json"):
        if (ART / f).exists() and not (backup / f).exists():
            shutil.copy2(ART / f, backup / f)
    copied = []
    for f in sorted(produced.iterdir()):
        if f.is_file():
            shutil.copy2(f, ART / f.name)
            copied.append(f.name)
    (ART / "BUILD_INFO.json").write_text(json.dumps({
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "duration_s": round(time.time() - t_all, 1),
        "notebook": NB.name, "oulad_dir": str(oulad), "files": copied,
        "provenance": "artefacts produits par l'exécution intégrale du notebook sur OULAD",
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n{len(copied)} artefacts installés dans {ART} en {time.time() - t_all:.0f} s : {copied}")

    # Résumé enrichi (version séparée ; offline_summary.json reste celui écrit par le notebook).
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import enrich_summary
    enrich_summary.main()


if __name__ == "__main__":
    main()
