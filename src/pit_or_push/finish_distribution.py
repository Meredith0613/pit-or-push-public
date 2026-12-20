"""Conditional finish distributions over the declared strategy sensitivity grid."""

from collections import Counter

from .full_race import FINISH_LAPS, GREEN_STOP_LOSS_MS, strategy_search_example
from .green_laps import DRIVERS, PIT_LOSS_MS, SUBJECT


SOFT_DEGRADATION_RATES = (0, 35, 70, 105)
RESTART_LOSSES_S = (PIT_LOSS_MS / 1000, GREEN_STOP_LOSS_MS / 1000)
RANKS = tuple(range(1, len(DRIVERS) + 1))


def _plan_schedule(candidate):
    return tuple((stop["green_lap"], stop["tyre_set"]) for stop in candidate["stops"])


def summarize_plan(candidates):
    """Retain the entire scenario denominator, including withheld outcomes."""
    if not candidates:
        raise ValueError("A conditional plan needs at least one declared scenario")
    first = candidates[0]
    schedule = _plan_schedule(first)
    total = len(candidates)
    counts = {car: Counter() for car in DRIVERS}
    withheld = Counter()
    for candidate in candidates:
        if (candidate["id"], candidate["initial_action"], _plan_schedule(candidate)) != (
            first["id"], first["initial_action"], schedule,
        ):
            raise ValueError("The plan's action, stop laps or tyre sets changed across scenarios")
        if candidate["status"] == "withheld":
            withheld[candidate["reason"]] += 1
            continue
        if candidate["status"] != "projected":
            raise ValueError("Expected a projected or explicitly withheld scenario outcome")
        order = candidate["finish_order"]
        if len(order) != len(DRIVERS) or set(order) != set(DRIVERS):
            raise ValueError("A projected finish order must contain each named driver exactly once")
        if candidate["finish_group_rank"] != order.index(SUBJECT) + 1:
            raise ValueError("The selected driver's projected rank disagrees with the finish order")
        for rank, car in enumerate(order, 1):
            counts[car][rank] += 1

    unknown = sum(withheld.values())
    complete = unknown == 0
    drivers = {}
    for car, ranks in counts.items():
        known_rank_sum = sum(rank * count for rank, count in ranks.items())
        mean_bounds = [
            (known_rank_sum + unknown * RANKS[0]) / total,
            (known_rank_sum + unknown * RANKS[-1]) / total,
        ]
        win_count = ranks[1]
        bottom_two_count = sum(ranks[rank] for rank in RANKS[-2:])
        drivers[car] = {
            "rank_counts": {str(rank): ranks[rank] for rank in RANKS},
            "rank_probabilities": {str(rank): ranks[rank] / total for rank in RANKS} if complete else None,
            "rank_probability_bounds": {
                str(rank): [ranks[rank] / total, (ranks[rank] + unknown) / total] for rank in RANKS
            },
            "expected_group_rank": mean_bounds[0] if complete else None,
            "expected_group_rank_bounds": mean_bounds,
            "win_probability": win_count / total if complete else None,
            "win_probability_bounds": [win_count / total, (win_count + unknown) / total],
            "bottom_two_probability": bottom_two_count / total if complete else None,
            "bottom_two_probability_bounds": [bottom_two_count / total, (bottom_two_count + unknown) / total],
            "worst_projected_rank": max(ranks, default=None),
        }
    likely_winners = None
    if complete:
        max_wins = max(counts[car][1] for car in DRIVERS)
        likely_winners = [car for car in DRIVERS if counts[car][1] == max_wins]
    return {
        "id": first["id"],
        "initial_action": first["initial_action"],
        "stop_schedule": [{"green_lap": lap, "tyre_set": tyre_set} for lap, tyre_set in schedule],
        "declared_scenarios": total,
        "projected_scenarios": total - unknown,
        "withheld_reasons": dict(withheld),
        "unsupported_probability_mass": unknown / total,
        "most_likely_winners": likely_winners,
        "drivers": drivers,
    }


def compare_expected_ranks(plans):
    """Compare fixed candidates by expected group rank, preserving all rank ties."""
    complete = [plan for plan in plans if plan["unsupported_probability_mass"] == 0]
    best_by_action = {}
    for action in ("pit", "stay"):
        alternatives = [plan for plan in complete if plan["initial_action"] == action]
        best_rank = min((plan["drivers"][SUBJECT]["expected_group_rank"] for plan in alternatives), default=None)
        best_by_action[action] = {
            "expected_group_rank": best_rank,
            "plan_ids": [
                plan["id"] for plan in alternatives if plan["drivers"][SUBJECT]["expected_group_rank"] == best_rank
            ],
        }
    pit_rank = best_by_action["pit"]["expected_group_rank"]
    stay_rank = best_by_action["stay"]["expected_group_rank"]
    if len(complete) != len(plans) or pit_rank is None or stay_rank is None:
        return {
            "status": "withheld",
            "reason": "The fixed candidate set lacks complete scenario coverage for both initial actions",
            "best_complete_by_action": best_by_action,
        }
    return {
        "status": "compared",
        "best_complete_by_action": best_by_action,
        "expected_rank_difference_pit_minus_stay": round(pit_rank - stay_rank, 6),
        "preferred_initial_action": (
            "equal_expected_rank" if pit_rank == stay_rank else "pit" if pit_rank < stay_rank else "stay"
        ),
    }


def conditional_finish_distribution(*, assume_pit_feasible):
    """Enumerate the fixed joint grid using the existing full-race strategy engine."""
    scenarios = []
    outcomes = {}
    scenario_count = len(SOFT_DEGRADATION_RATES) * len(RESTART_LOSSES_S)
    assumptions = None
    for rate in SOFT_DEGRADATION_RATES:
        report = strategy_search_example(
            assume_pit_feasible=assume_pit_feasible, soft_degradation_ms_per_lap=rate, allow_rival_response=True,
        )
        if assumptions is None:
            assumptions = {
                **report["assumptions"],
                "pace": (
                    "Cedar's soft pace declines linearly with its completed tyre age at the scenario rate. "
                    "Hard and medium pace stay constant. One-lap warm-up remains separate."
                ),
                "conditions": (
                    f"{FINISH_LAPS} dry green laps to a same-lap group finish. No more neutralizations or retirements. "
                    "Cars outside the group do not interact."
                ),
                "ranking": "Minimize expected group rank over the whole grid. Equal expected ranks tie.",
                "sensitivity": "Vary Cedar's restart loss and soft degradation. All joint settings carry equal weight.",
            }
        if tuple(case["restart_pit_loss_s"] for case in report["cases"]) != RESTART_LOSSES_S:
            raise ValueError("The strategy search does not match the declared restart-loss settings")
        for case in report["cases"]:
            candidates = case["candidates"]
            ids = {candidate["id"] for candidate in candidates}
            actions = Counter(candidate["initial_action"] for candidate in candidates)
            if len(candidates) != 8 or len(ids) != 8 or actions != {"pit": 4, "stay": 4}:
                raise ValueError("Expected the same eight fixed candidates in every setting")
            if outcomes and ids != set(outcomes):
                raise ValueError("Candidate identities changed across scenarios")
            for candidate in candidates:
                outcomes.setdefault(candidate["id"], []).append(candidate)
            scenarios.append({
                "soft_degradation_ms_per_tyre_lap": rate,
                "restart_pit_loss_s": case["restart_pit_loss_s"],
                "weight": 1 / scenario_count,
                "candidates": candidates,
            })

    plans = [summarize_plan(candidates) for candidates in outcomes.values()]
    return {
        "scope": "Conditional model-implied finish distributions for an illustrative six-car group",
        "drivers": DRIVERS,
        "selected_car": SUBJECT,
        "assumptions": assumptions,
        "weighting": {
            "soft_degradation_ms_per_tyre_lap": SOFT_DEGRADATION_RATES,
            "restart_pit_loss_s": RESTART_LOSSES_S,
            "declared_scenarios": scenario_count,
            "weight_per_scenario": 1 / scenario_count,
            "interpretation": "Equal illustrative joint weights; probability calibration and historical coverage are unverified.",
        },
        "plans": plans,
        "strategy_comparison": compare_expected_ranks(plans),
        "scenarios": scenarios,
    }
