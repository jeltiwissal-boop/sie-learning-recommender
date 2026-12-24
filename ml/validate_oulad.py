"""Validation complète du jeu OULAD avant tout entraînement.

Contrôle, d'après la description officielle (OULAD.names) :
  1. présence des 7 tables et de leurs colonnes exactes ;
  2. volumétrie (22 présentations, 6 364 pages VLE, 32 593 inscriptions — 32 953 dans .names est une coquille —, 206 évaluations,
     173 912 rendus, 10 655 280 lignes de logs VLE) ;
  3. unicité des clés primaires ;
  4. intégrité référentielle de toutes les relations ;
  5. domaines de valeurs (résultats, types d'évaluation, scores, dates dans la présentation).

Usage : python ml/validate_oulad.py --oulad-dir data/oulad [--report artifacts/oulad_validation.json]
Code de sortie 0 si aucune erreur bloquante, 1 sinon. Les écarts non bloquants sont des « warnings ».
"""
import argparse
import json
import os
import sys
import time

import numpy as np
import pandas as pd

SCHEMA = {
    "courses.csv": ["code_module", "code_presentation", "module_presentation_length"],
    "assessments.csv": ["code_module", "code_presentation", "id_assessment", "assessment_type", "date", "weight"],
    "vle.csv": ["id_site", "code_module", "code_presentation", "activity_type", "week_from", "week_to"],
    "studentInfo.csv": ["code_module", "code_presentation", "id_student", "gender", "region", "highest_education",
                        "imd_band", "age_band", "num_of_prev_attempts", "studied_credits", "disability", "final_result"],
    "studentRegistration.csv": ["code_module", "code_presentation", "id_student", "date_registration",
                                "date_unregistration"],
    "studentAssessment.csv": ["id_assessment", "id_student", "date_submitted", "is_banked", "score"],
    "studentVle.csv": ["code_module", "code_presentation", "id_student", "id_site", "date", "sum_click"],
}
# Le fichier .names nomme la durée « length » ; le CSV publié la nomme module_presentation_length.
ALIASES = {"courses.csv": {"length": "module_presentation_length"}}
EXPECTED_ROWS = {
    # OULAD.names annonce 32 953 inscriptions : coquille (chiffres inversés). Les CSV publiés et les sorties
    # exécutées du notebook (eda.n_registrations) en comptent 32 593 ; c'est cette référence qui est contrôlée.
    "courses.csv": 22, "vle.csv": 6364, "studentInfo.csv": 32593, "studentRegistration.csv": 32593,
    "assessments.csv": 206, "studentAssessment.csv": 173912, "studentVle.csv": 10655280,
}
KEYS3 = ["code_module", "code_presentation", "id_student"]
KEYS2 = ["code_module", "code_presentation"]


class Report:
    def __init__(self):
        self.checks, self.t0 = [], time.time()

    def add(self, name, ok, detail="", level="error"):
        self.checks.append({"check": name, "ok": bool(ok), "level": "ok" if ok else level, "detail": detail})
        mark = "OK  " if ok else ("ERR " if level == "error" else "WARN")
        print(f"[{mark}] {name}{' — ' + detail if detail else ''}", flush=True)

    @property
    def errors(self):
        return [c for c in self.checks if c["level"] == "error"]

    def to_dict(self, d):
        return {"oulad_dir": os.path.abspath(d), "duration_s": round(time.time() - self.t0, 1),
                "n_checks": len(self.checks), "n_errors": len(self.errors),
                "n_warnings": sum(c["level"] == "warning" for c in self.checks), "checks": self.checks}


def anti(left, right, on):
    """Lignes de `left` sans correspondance dans `right` (jointure anti)."""
    m = left[on].drop_duplicates().merge(right[on].drop_duplicates(), on=on, how="left", indicator=True)
    return int((m["_merge"] == "left_only").sum())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--oulad-dir", default=os.environ.get("OULAD_DIR", "data/oulad"))
    ap.add_argument("--report", default="artifacts/oulad_validation.json")
    ap.add_argument("--chunksize", type=int, default=2_000_000)
    a = ap.parse_args()
    R, D = Report(), a.oulad_dir

    # 1. présence et schéma -------------------------------------------------------------------
    missing = [f for f in SCHEMA if not os.path.exists(os.path.join(D, f))]
    R.add("7 tables présentes", not missing, f"manquantes : {missing}" if missing else D)
    if missing:
        json.dump(R.to_dict(D), open(a.report, "w"), indent=2, ensure_ascii=False)
        sys.exit(1)
    for f, cols in SCHEMA.items():
        head = pd.read_csv(os.path.join(D, f), nrows=0).columns.tolist()
        head = [ALIASES.get(f, {}).get(c, c) for c in head]
        R.add(f"schéma {f}", head == cols, "" if head == cols else f"attendu {cols}, lu {head}")

    # 2. chargement des petites tables --------------------------------------------------------
    rd = lambda f: pd.read_csv(os.path.join(D, f), na_values="?").rename(columns=ALIASES.get(f, {}))
    courses, ass, vle = rd("courses.csv"), rd("assessments.csv"), rd("vle.csv")
    info, reg, sass = rd("studentInfo.csv"), rd("studentRegistration.csv"), rd("studentAssessment.csv")
    for f, df in [("courses.csv", courses), ("assessments.csv", ass), ("vle.csv", vle), ("studentInfo.csv", info),
                  ("studentRegistration.csv", reg), ("studentAssessment.csv", sass)]:
        R.add(f"volumétrie {f}", len(df) == EXPECTED_ROWS[f], f"{len(df):,} lignes (attendu {EXPECTED_ROWS[f]:,})")

    # 3. clés primaires -----------------------------------------------------------------------
    for name, df, key in [("courses", courses, KEYS2), ("assessments", ass, ["id_assessment"]),
                          ("vle", vle, ["id_site"]), ("studentInfo", info, KEYS3),
                          ("studentRegistration", reg, KEYS3), ("studentAssessment", sass, ["id_assessment", "id_student"])]:
        d = int(df.duplicated(key).sum())
        R.add(f"clé primaire {name} {tuple(key)}", d == 0, f"{d} doublons" if d else "unique")

    # 4. intégrité référentielle (petites tables) ---------------------------------------------
    for name, df in [("assessments", ass), ("vle", vle), ("studentInfo", info), ("studentRegistration", reg)]:
        n = anti(df, courses, KEYS2)
        R.add(f"{name} → courses", n == 0, f"{n} présentations orphelines" if n else "")
    n1, n2 = anti(info, reg, KEYS3), anti(reg, info, KEYS3)
    R.add("studentInfo ↔ studentRegistration (1:1)", n1 == 0 and n2 == 0, f"{n1} / {n2} sans correspondance")
    n = anti(sass, ass, ["id_assessment"])
    R.add("studentAssessment → assessments", n == 0, f"{n} évaluations inconnues" if n else "")
    sa = sass.merge(ass[["id_assessment"] + KEYS2], on="id_assessment", how="left")
    n = anti(sa.dropna(subset=KEYS2), info, KEYS3)
    R.add("studentAssessment → inscription (module, présentation, étudiant)", n == 0,
          f"{n} rendus d'étudiants non inscrits" if n else "", level="warning")

    # 5. domaines -----------------------------------------------------------------------------
    ok = set(info.final_result.unique()) <= {"Pass", "Fail", "Withdrawn", "Distinction"}
    R.add("final_result ∈ {Pass, Fail, Withdrawn, Distinction}", ok, str(sorted(info.final_result.unique())))
    ok = set(ass.assessment_type.unique()) <= {"TMA", "CMA", "Exam"}
    R.add("assessment_type ∈ {TMA, CMA, Exam}", ok, str(sorted(ass.assessment_type.unique())))
    sc = sass.score.dropna()
    R.add("score ∈ [0, 100]", bool(sc.between(0, 100).all()),
          f"{int(sass.score.isna().sum())} scores manquants ('?')", level="error")
    R.add("is_banked ∈ {0, 1}", set(sass.is_banked.unique()) <= {0, 1})
    w = reg.merge(info[KEYS3 + ["final_result"]], on=KEYS3)
    unreg_not_w = int((w.date_unregistration.notna() & (w.final_result != "Withdrawn")).sum())
    w_no_unreg = int((w.date_unregistration.isna() & (w.final_result == "Withdrawn")).sum())
    R.add("désinscription ⇔ Withdrawn", unreg_not_w == 0 and w_no_unreg == 0,
          f"{unreg_not_w} désinscrits non « Withdrawn », {w_no_unreg} « Withdrawn » sans date (anomalies connues du jeu)",
          level="warning")
    R.add("week_from ≤ week_to (quand renseignés)",
          bool((vle.dropna(subset=["week_from", "week_to"]).eval("week_from <= week_to")).all()))

    # 6. studentVle par blocs -----------------------------------------------------------------
    sites = vle.set_index("id_site")[KEYS2]
    keys_info = set(map(tuple, info[KEYS3].astype(str).values))
    length = courses.set_index(KEYS2)["module_presentation_length"]
    stats = dict(rows=0, unknown_site=0, site_course_mismatch=0, unknown_reg=0, bad_click=0, after_end=0,
                 dup_key=0, min_date=10**9, max_date=-10**9, clicks=0)
    seen_keys = set()
    t0 = time.time()
    for ch in pd.read_csv(os.path.join(D, "studentVle.csv"), chunksize=a.chunksize,
                          dtype={"code_module": "str", "code_presentation": "str", "id_student": "int32",
                                 "id_site": "int32", "date": "int16", "sum_click": "int32"}):
        stats["rows"] += len(ch)
        known = ch.id_site.isin(sites.index)
        stats["unknown_site"] += int((~known).sum())
        sv = sites.reindex(ch.id_site.values)
        stats["site_course_mismatch"] += int(((sv.code_module.values != ch.code_module.values) |
                                              (sv.code_presentation.values != ch.code_presentation.values))[known.values].sum())
        k3 = ch[KEYS3].astype(str).drop_duplicates()
        new = [t for t in map(tuple, k3.values) if t not in seen_keys]
        seen_keys.update(new)
        stats["unknown_reg"] += sum(t not in keys_info for t in new)
        stats["bad_click"] += int((ch.sum_click <= 0).sum())
        L = length.reindex(pd.MultiIndex.from_arrays([ch.code_module, ch.code_presentation])).values
        stats["after_end"] += int((ch.date.values > L).sum())
        stats["min_date"] = min(stats["min_date"], int(ch.date.min()))
        stats["max_date"] = max(stats["max_date"], int(ch.date.max()))
        stats["clicks"] += int(ch.sum_click.sum())
        print(f"   studentVle : {stats['rows']:,} lignes lues ({time.time() - t0:.0f} s)", flush=True)
    R.add("volumétrie studentVle.csv", stats["rows"] == EXPECTED_ROWS["studentVle.csv"],
          f"{stats['rows']:,} lignes (attendu {EXPECTED_ROWS['studentVle.csv']:,})")
    R.add("studentVle → vle (id_site)", stats["unknown_site"] == 0, f"{stats['unknown_site']} pages inconnues")
    R.add("studentVle : (module, présentation) cohérents avec vle", stats["site_course_mismatch"] == 0,
          f"{stats['site_course_mismatch']} incohérences")
    R.add("studentVle → inscription (module, présentation, étudiant)", stats["unknown_reg"] == 0,
          f"{stats['unknown_reg']} triplets sans inscription")
    R.add("sum_click > 0", stats["bad_click"] == 0, f"{stats['bad_click']} lignes ≤ 0")
    R.add("date ≤ durée de la présentation", stats["after_end"] == 0,
          f"{stats['after_end']} logs après la fin ; dates observées [{stats['min_date']}, {stats['max_date']}]",
          level="warning")

    out = R.to_dict(D)
    out["summary"] = {"students": int(info.id_student.nunique()), "registrations": len(info),
                      "presentations": len(courses), "vle_pages": len(vle), "vle_rows": stats["rows"],
                      "total_clicks": stats["clicks"], "students_with_vle": len(seen_keys)}
    os.makedirs(os.path.dirname(a.report) or ".", exist_ok=True)
    with open(a.report, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(f"\n{out['n_checks']} contrôles · {out['n_errors']} erreur(s) · {out['n_warnings']} avertissement(s) → {a.report}")
    sys.exit(1 if out["n_errors"] else 0)


if __name__ == "__main__":
    main()
