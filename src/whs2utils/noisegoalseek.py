import copy
import logging
from datetime import datetime
from typing import Dict, List, Tuple

from .noisemodels import *
from .noiseio import *
from .noiserun import runscenario


def param_signature(p: Param) -> tuple:
    """Build a hashable signature of a Param's non-speed fields.

    Two Params with the same signature differ only in kph and can be
    treated as a single goal-seek run.
    """
    sources_sig = tuple(
        (t, s.set, s.sval, s.sht)
        for t, s in sorted(p.sources.items())
    )
    return (
        p.v,
        p.rht,
        p.tlen,
        p.slen,
        p.refpt,
        p.dirn,
        p.rstart,
        p.rlen,
        p.pstart,
        p.plen,
        p.corr,
        p.railht,
        p.toffset,
        p.barrier1.key,
        p.barrier2.key,
        sources_sig,
    )


def dedupe_params(params: Dict[str, Param]) -> List[Tuple[Param, List[str]]]:
    """Group params by their non-speed signature.

    Returns a list of (representative_param, [original_keys]).
    """
    buckets: Dict[tuple, Tuple[Param, List[str]]] = {}
    for p in params.values():
        sig = param_signature(p)
        if sig not in buckets:
            buckets[sig] = (p, [p.key])
        else:
            buckets[sig][1].append(p.key)
    return list(buckets.values())


def _maxdb_at_kph(run_id: str, r: Receptor, p: Param, kph: float) -> float:
    p.kph = kph
    (_, impact) = runscenario(run_id, r, p)
    return impact.maxdb


def goalseek_kph(
    run_id: str,
    r: Receptor,
    p: Param,
    target_db: float,
    lo: float = 100.0,
    hi: float = 400.0,
    tol: float = 0.01,
    max_iter: int = 40,
) -> dict:
    """Find kph in [lo, hi] such that maxdb(kph) == target_db.

    Noise scales as k*log10(kph) (k>=0) so maxdb is monotonically
    non-decreasing in kph; bisection is sufficient.
    """
    q = copy.deepcopy(p)

    db_lo = _maxdb_at_kph(run_id, r, q, lo)
    db_hi = _maxdb_at_kph(run_id, r, q, hi)

    if db_lo > target_db:
        return {
            "status": "below_range",
            "solved_kph": None,
            "final_maxdb": db_lo,
            "iterations": 0,
        }
    if db_hi < target_db:
        return {
            "status": "above_range",
            "solved_kph": None,
            "final_maxdb": db_hi,
            "iterations": 0,
        }

    a, b = lo, hi
    fa, fb = db_lo - target_db, db_hi - target_db
    iterations = 0
    mid = a
    fm = fa
    for i in range(max_iter):
        iterations = i + 1
        mid = 0.5 * (a + b)
        fm = _maxdb_at_kph(run_id, r, q, mid) - target_db
        if abs(fm) < tol or (b - a) < 0.1:
            break
        if (fa <= 0 and fm <= 0) or (fa >= 0 and fm >= 0):
            a, fa = mid, fm
        else:
            b, fb = mid, fm

    status = "ok" if abs(fm) < tol else "not_converged"
    return {
        "status": status,
        "solved_kph": mid,
        "final_maxdb": fm + target_db,
        "iterations": iterations,
    }


def run_goalseek(target: float = 57.5, lo: float = 100.0, hi: float = 400.0) -> None:
    run_id = datetime.now().strftime("%Y%m%d%H%M%S")

    logging.basicConfig(
        filename=f"noisedata/logs/log-{run_id}.log",
        filemode="w",
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    print("Loading receptors")
    receptors = load_receptors_csv("noisedata/WHS2 Noise Analysis 2025 - Receptors.csv")
    print(f"Loaded {len(receptors)} receptors")
    print("Loading barriers")
    barriers = load_barriers_csv("noisedata/WHS2 Noise Analysis 2025 - Barriers.csv")
    print(f"Loaded {len(barriers)} barriers")
    print("Loading sourcesets")
    sourcesets = load_sourcesets_csv("noisedata/WHS2 Noise Analysis 2025 - Sources.csv")
    print(f"Loaded {len(sourcesets)} sourcesets")
    print("Loading params")
    params = load_params_csv(
        "noisedata/WHS2 Noise Analysis 2025 - Params.csv", barriers, sourcesets
    )
    print(f"Loaded {len(params)} params")

    buckets = dedupe_params(params)
    print(f"Deduplicated to {len(buckets)} unique param signatures (from {len(params)})")

    # Identify the source-set name for each bucket by looking it up in sourcesets
    # (the Param.sources dict is the same object the loader stored, so identity match works)
    source_set_name_by_id = {id(v): k for k, v in sourcesets.items()}

    results: List[GoalSeekResult] = []

    for r in receptors.values():
        for (rep, keys) in buckets:
            print(f"Goal-seek receptor {r.key}, bucket rep {rep.key} ({len(keys)} params)")
            outcome = goalseek_kph(run_id, r, rep, target, lo=lo, hi=hi)

            solved = outcome["solved_kph"]
            final = outcome["final_maxdb"]

            results.append(
                GoalSeekResult(
                    run=run_id,
                    receptor=r.key,
                    param=rep.key,
                    param_keys_in_bucket=";".join(keys),
                    barrier1=rep.barrier1.key,
                    barrier2=rep.barrier2.key,
                    sources=source_set_name_by_id.get(id(rep.sources), ""),
                    target_db=target,
                    solved_kph="" if solved is None else round(solved, 2),
                    final_maxdb="" if final is None else round(final, 3),
                    status=outcome["status"],
                    iterations=outcome["iterations"],
                )
            )

    out_path = f"noisedata/{run_id}_goalseek.csv"
    write_list_to_csv(results, out_path)
    print(f"Wrote {len(results)} rows to {out_path}")
