import pytest

from pit_or_push.decision_boundary import sweep
from pit_or_push.finish_distribution import RANKS, compare_expected_ranks, conditional_finish_distribution, summarize_plan
from pit_or_push.full_race import FINISH_LAPS, GREEN_STOP_LOSS_MS, STAY_STOP_LAP, PitStop, compare_to_finish
from pit_or_push.green_laps import (
    BASE_LAP_MS, DEFAULT_GAIN_MS, DRIVERS, HEADWAY_MS, PIT_LOSS_MS,
    QUEUE_GAPS_MS, SC_TRANSIT_MS, SUBJECT, VIRTUAL_CROSSINGS_MS,
    TyreState, advance_green_lap, compare_branches, synthetic_five_laps,
)


def test_independent_queue_and_equal_actions():
    assert list(DRIVERS) == ["A", "B", "C", "D", "E", "F"]
    assert list(VIRTUAL_CROSSINGS_MS.values()) == [0, 1250, 4000, 5750, 9000, 11250]
    assert tuple(b - a for a, b in zip(VIRTUAL_CROSSINGS_MS.values(), list(VIRTUAL_CROSSINGS_MS.values())[1:])) == QUEUE_GAPS_MS
    tyres = TyreState("hard", 6)
    result = compare_branches(0, tyres, tyres)
    assert result["stay"] == result["pit"]


def test_passing_requires_catching_and_headway():
    order, crossings = ["A", SUBJECT], {"A": 0, SUBJECT: 1900}
    checks = []
    for lap in range(1, 5):
        order, crossings, check = advance_green_lap(lap, order, crossings, 700)
        checks.append(check)
    assert [check["starting_gap_s"] for check in checks] == [1.9, 1.2, 0.5, 0.3]
    assert [check["passed_car"] for check in checks] == [None, None, None, "A"]
    assert order == [SUBJECT, "A"]
    assert crossings["A"] - crossings[SUBJECT] >= HEADWAY_MS


def test_paired_lap_crossings_and_boundary():
    fixture = synthetic_five_laps(assume_pit_feasible=True)
    pair = compare_branches(PIT_LOSS_MS, fixture["stay_tyres"], fixture["pit_tyres"])
    for branch in pair["stay"], pair["pit"]:
        previous = -1
        for lap in branch["laps"]:
            ordered = lap["field"]
            crossings = [round(row["crossing_s"] * 1000) for row in ordered]
            assert crossings[0] > previous
            assert all(b - a >= HEADWAY_MS for a, b in zip(crossings, crossings[1:]))
            assert len({row["car"] for row in ordered}) == len(DRIVERS)
            previous = crossings[-1]
            for row in ordered:
                if row["car"] != SUBJECT:
                    expected = VIRTUAL_CROSSINGS_MS[row["car"]] + SC_TRANSIT_MS + BASE_LAP_MS * lap["green_laps_completed"]
                    assert round(row["crossing_s"] * 1000) == expected

    rows, *_ = sweep(assume_pit_feasible=True)
    assert rows == sweep(assume_pit_feasible=True)[0]
    assert len(rows) == 627
    by_cell = {(row["pit_loss_s"], row["fresh_tyre_gain_s_per_lap"]): row for row in rows}
    default = by_cell[PIT_LOSS_MS / 1000, DEFAULT_GAIN_MS / 1000]
    assert (default["stay_rank_lap_5"], default["pit_rank_lap_5"], default["pit_minus_stay_elapsed_s"]) == (3, 3, -1.7)
    assert by_cell[3.75, 2.0]["pit_rank_lap_5"] == 1
    assert by_cell[1.75, 1.25]["status"] == "withheld"
    assert {row["outcome"] for row in rows} == {
        "Stay finishes ahead", "Equal scenario rank", "Pit finishes ahead", "Withheld",
    }
    with pytest.raises(ValueError, match="assumed explicitly"):
        synthetic_five_laps(assume_pit_feasible=False)


def test_complete_plans_respect_inventory_and_schedule():
    kwargs = dict(
        finish_lap=FINISH_LAPS, starting_set="used",
        tyre_sets={"used": TyreState("hard", 6), "fresh": TyreState("medium", 0, 600, 750)},
        compounds_used={"hard"}, stay_stops=(PitStop(STAY_STOP_LAP, GREEN_STOP_LOSS_MS, "fresh"),),
        pit_stops=(PitStop(0, PIT_LOSS_MS, "fresh"),), assume_pit_feasible=True,
    )
    result = compare_to_finish(**kwargs)
    assert all(branch["dry_compounds_used"] == ["hard", "medium"] for branch in (result["pit"], result["stay"]))
    assert len(result["pit"]["laps"]) == FINISH_LAPS + 1
    with pytest.raises(ValueError, match="distinct available replacement"):
        compare_to_finish(**{**kwargs, "pit_stops": (PitStop(0, PIT_LOSS_MS, "fresh"), PitStop(5, GREEN_STOP_LOSS_MS, "fresh"))})
    with pytest.raises(ValueError, match="permitted and executable"):
        compare_to_finish(**{**kwargs, "assume_pit_feasible": False})


def test_equal_weight_fixed_plan_distributions():
    report = conditional_finish_distribution(assume_pit_feasible=True)
    assert report == conditional_finish_distribution(assume_pit_feasible=True)
    assert len(report["scenarios"]) == len(report["plans"]) == 8
    assert sum(scenario["weight"] for scenario in report["scenarios"]) == 1
    for plan in report["plans"]:
        assert plan["projected_scenarios"] == 8
        outcomes = [next(candidate for candidate in scenario["candidates"] if candidate["id"] == plan["id"])
                    for scenario in report["scenarios"]]
        for candidate in outcomes:
            assert [(stop["green_lap"], stop["tyre_set"]) for stop in candidate["stops"]] == [
                (stop["green_lap"], stop["tyre_set"]) for stop in plan["stop_schedule"]
            ]
            assert set(candidate["finish_order"]) == set(DRIVERS)
        for car, driver in plan["drivers"].items():
            ranks = [candidate["finish_order"].index(car) + 1 for candidate in outcomes]
            assert driver["expected_group_rank"] == sum(ranks) / 8
            assert sum(driver["rank_probabilities"].values()) == 1
        for rank in RANKS:
            assert sum(driver["rank_probabilities"][str(rank)] for driver in plan["drivers"].values()) == 1
    assert report["strategy_comparison"]["best_complete_by_action"]["pit"]["expected_group_rank"] == 3.25
    assert report["strategy_comparison"]["best_complete_by_action"]["stay"]["expected_group_rank"] == 5.25


def test_unknown_outcomes_retain_their_weights():
    order = list(DRIVERS)
    candidate = {
        "id": "pit-medium", "initial_action": "pit", "stops": [{"green_lap": 0, "tyre_set": "fresh"}],
        "status": "projected", "finish_order": order, "finish_group_rank": 3,
    }
    plan = summarize_plan([candidate, {**candidate, "status": "withheld", "reason": "Unsupported traffic"}])
    assert plan["unsupported_probability_mass"] == 0.5
    assert plan["drivers"][SUBJECT]["expected_group_rank"] is None
    assert plan["drivers"][SUBJECT]["expected_group_rank_bounds"] == [2.0, 4.5]
    assert compare_expected_ranks([plan])["status"] == "withheld"
    with pytest.raises(ValueError, match="each named driver"):
        summarize_plan([{**candidate, "finish_order": ["A"] * 6}])
