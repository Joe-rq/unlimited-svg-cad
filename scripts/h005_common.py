"""Pure, locally testable h005 protocol helpers."""
import math
import random
import statistics

ATTENTION_TARGETS = {"q_proj", "k_proj", "v_proj", "o_proj"}
MLP_TARGETS = {"gate_proj", "up_proj", "down_proj"}


def _select_lora_targets(linear_names, is_vision):
    """Select full module paths: attention q/k/v/o + shared experts only."""
    targets = []
    for name in linear_names:
        leaf = name.rsplit(".", 1)[-1]
        attention = ".self_attn." in name and leaf in ATTENTION_TARGETS
        shared = (".mlp.shared_experts." in name and leaf in MLP_TARGETS)
        if not is_vision(name) and (attention or shared):
            targets.append(name)
    return sorted(targets)


def exact_sign_p(wins, losses):
    """One-sided exact sign test P[X >= wins], X~Binomial(wins+losses, .5)."""
    n = wins + losses
    if n == 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(wins, n + 1)) / (2 ** n)


def _percentile(sorted_values, q):
    pos = (len(sorted_values) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = pos - lo
    return sorted_values[lo] * (1 - frac) + sorted_values[hi] * frac


def paired_statistics(base_f1, rft_f1, n_boot=10000, seed=42):
    """Frozen paired thresholds: win/loss ±0.005, severe degradation <-0.10."""
    if len(base_f1) != len(rft_f1) or not base_f1:
        raise ValueError("paired inputs must be non-empty and have equal length")
    diffs = [float(r) - float(b) for b, r in zip(base_f1, rft_f1)]
    eps = 1e-12  # exact decimal thresholds must not flip on binary float noise
    wins = sum(d > 0.005 + eps for d in diffs)
    losses = sum(d < -0.005 - eps for d in diffs)
    rng = random.Random(seed)
    n = len(diffs)
    boot = sorted(
        statistics.fmean(diffs[rng.randrange(n)] for _ in range(n))
        for _ in range(n_boot))
    return {
        "n": n,
        "base_f1_mean": statistics.fmean(base_f1),
        "rft_f1_mean": statistics.fmean(rft_f1),
        "paired_diff_mean": statistics.fmean(diffs),
        "wins": wins,
        "losses": losses,
        "ties": n - wins - losses,
        "severe_degradation": sum(d < -0.10 - eps for d in diffs),
        "sign_p": exact_sign_p(wins, losses),
        "bootstrap_ci95": [_percentile(boot, 0.025),
                           _percentile(boot, 0.975)],
        "bootstrap_reps": n_boot,
        "bootstrap_seed": seed,
    }


def mechanical_gate(stats, renderable_rate, integrity, n=36):
    """Conservative resolution of prereg's conflicting significance clauses."""
    checks = {
        "n_36": n == 36,
        "integrity": bool(integrity),
        "renderable": renderable_rate >= 0.980,
        "line_f1": stats["rft_f1_mean"] >= 0.910,
        "wins_gt_losses": stats["wins"] > stats["losses"],
        "significant": stats["sign_p"] < 0.05,
        "no_severe_degradation": stats["severe_degradation"] == 0,
    }
    if not checks["n_36"] or not checks["integrity"]:
        verdict = "uncertain"
    elif not all(checks[key] for key in
                 ("renderable", "line_f1", "wins_gt_losses",
                  "no_severe_degradation")):
        verdict = "failure"
    elif not checks["significant"]:
        verdict = "uncertain"
    else:
        verdict = "success"
    return {"verdict": verdict, "checks": checks,
            "significance_rule": "lone significance shortfall is conservatively uncertain"}
