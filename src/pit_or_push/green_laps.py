"""Deterministic green-lap traffic model on the fictional Juniper Circuit."""

from dataclasses import asdict, dataclass
from itertools import accumulate


# A synthetic design, independent of race records: six fictional drivers, five
# deliberately varied adjacent gaps, and an invented constant lap time.
DRIVERS = {
    "A": "Aster", "B": "Birch", "C": "Cedar",
    "D": "Dune", "E": "Ember", "F": "Flint",
}
SUBJECT = "C"
QUEUE_GAPS_MS = (1_250, 2_750, 1_750, 3_250, 2_250)
VIRTUAL_CROSSINGS_MS = dict(zip(DRIVERS, accumulate(QUEUE_GAPS_MS, initial=0), strict=True))
RIVAL_EXIT_MS = {car: time for car, time in VIRTUAL_CROSSINGS_MS.items() if car != SUBJECT}
STAY_EXIT_MS = VIRTUAL_CROSSINGS_MS[SUBJECT]
PIT_LOSS_MS = 3_750
DEFAULT_GAIN_MS = 1_250
WARMUP_MS = 750
SC_TRANSIT_MS = 73_000
BASE_LAP_MS = 87_500
HEADWAY_MS = 300
GREEN_LAPS = 5


@dataclass(frozen=True)
class TyreState:
    compound: str
    age_laps: int
    pace_gain_ms: int = 0
    first_lap_warmup_ms: int = 0


def validate_headway(ordered_times):
    if any(later - earlier < HEADWAY_MS for earlier, later in zip(ordered_times, ordered_times[1:])):
        raise ValueError("Crossing times do not support the modeled order and headway")


def lap_state(lap, order, crossings, pass_check=None):
    ordered_times = [crossings[car] for car in order]
    validate_headway(ordered_times)
    return {
        "green_laps_completed": lap,
        "subject_group_rank": order.index(SUBJECT) + 1,
        "field": [
            {
                "car": car,
                "crossing_s": crossings[car] / 1000,
                "gap_to_leader_s": (crossings[car] - ordered_times[0]) / 1000,
            }
            for car in order
        ],
        "subject_pass_check": pass_check,
    }


def validate_tyre_state(tyres):
    if not 0 <= tyres.pace_gain_ms < BASE_LAP_MS or min(tyres.age_laps, tyres.first_lap_warmup_ms) < 0:
        raise ValueError("The assumed tyre age, pace or warm-up is invalid")


def advance_green_lap(lap, order, crossings, pace_gain, *, rival_pace_gains=None, allow_rival_response=False):
    """Apply shared green-flag traffic rules before any separate pit transition."""
    order = order.copy()
    rival_pace_gains = rival_pace_gains or {}
    next_crossings = {
        car: crossings[car] + BASE_LAP_MS - rival_pace_gains.get(car, 0)
        for car in crossings if car != SUBJECT
    }
    free_crossing = crossings[SUBJECT] + BASE_LAP_MS - pace_gain
    subject_crossing = free_crossing
    position = order.index(SUBJECT)
    ahead = order[position - 1] if position else None
    passed = None
    starting_gap = None

    if ahead:
        starting_gap = crossings[SUBJECT] - crossings[ahead]
        # Leave room for the pass after catching and cap passing at one car.
        earliest_after_pass = free_crossing
        if position > 1:
            earliest_after_pass = max(free_crossing, next_crossings[order[position - 2]] + HEADWAY_MS)
        if earliest_after_pass <= next_crossings[ahead] - HEADWAY_MS:
            subject_crossing = earliest_after_pass
            order[position - 1:position + 1] = [SUBJECT, ahead]
            position -= 1
            passed = ahead
        else:
            subject_crossing = max(free_crossing, next_crossings[ahead] + HEADWAY_MS)

    rival_response = None
    if position + 1 < len(order):
        behind = order[position + 1]
        follower_free = next_crossings[behind]
        if follower_free - subject_crossing < HEADWAY_MS:
            if not allow_rival_response or passed:
                raise ValueError(f"Lap {lap} needs an unmodeled response from {DRIVERS.get(behind, behind)}")
            earliest_pass = follower_free
            if position:
                earliest_pass = max(earliest_pass, next_crossings[order[position - 1]] + HEADWAY_MS)
            if earliest_pass <= subject_crossing - HEADWAY_MS:
                next_crossings[behind] = earliest_pass
                order[position:position + 2] = [behind, SUBJECT]
                passed_subject = True
            else:
                next_crossings[behind] = subject_crossing + HEADWAY_MS
                passed_subject = False
            rival_response = {
                "rival_car": behind,
                "starting_gap_s": (crossings[behind] - crossings[SUBJECT]) / 1000,
                "rival_free_crossing_s": follower_free / 1000,
                "subject_crossing_s": subject_crossing / 1000,
                "rival_crossing_s": next_crossings[behind] / 1000,
                "passed_subject": passed_subject,
                "traffic_delay_s": (next_crossings[behind] - follower_free) / 1000,
            }
    next_crossings[SUBJECT] = subject_crossing
    if min(next_crossings.values()) <= max(crossings.values()):
        raise ValueError(f"Lap {lap} overlaps the previous lap crossing group")
    check = {
        "car_ahead_at_lap_start": ahead,
        "starting_gap_s": starting_gap / 1000 if starting_gap is not None else None,
        "free_pace_gain_s": pace_gain / 1000,
        "passed_car": passed,
        "traffic_delay_s": (subject_crossing - free_crossing) / 1000,
    }
    if rival_response is not None:
        check["rival_response"] = rival_response
    return order, next_crossings, check


def project_branch(exit_crossings, tyres):
    """Advance one branch with fixed rival crossings and at most one pass per lap."""
    validate_tyre_state(tyres)
    crossings = {car: arrival + SC_TRANSIT_MS for car, arrival in exit_crossings.items()}
    order = sorted(crossings, key=crossings.__getitem__)
    laps = [lap_state(0, order, crossings)]

    for lap in range(1, GREEN_LAPS + 1):
        warmup = tyres.first_lap_warmup_ms if lap == 1 else 0
        order, crossings, pass_check = advance_green_lap(lap, order, crossings, tyres.pace_gain_ms - warmup)
        laps.append(lap_state(lap, order, crossings, pass_check))

    return {"tyres_at_restart": asdict(tyres), "laps": laps}


def compare_branches(pit_loss_ms, stay_tyres, pit_tyres):
    if pit_loss_ms < 0:
        raise ValueError("The scenario needs a nonnegative pit loss")
    stay_exits = {**RIVAL_EXIT_MS, SUBJECT: STAY_EXIT_MS}
    pit_exits = {**RIVAL_EXIT_MS, SUBJECT: STAY_EXIT_MS + pit_loss_ms}
    stay = project_branch(stay_exits, stay_tyres)
    pit = project_branch(pit_exits, pit_tyres)
    restart_cost = pit["laps"][0]["subject_group_rank"] - stay["laps"][0]["subject_group_rank"]
    final_cost = pit["laps"][-1]["subject_group_rank"] - stay["laps"][-1]["subject_group_rank"]
    return {
        "stay": stay,
        "pit": pit,
        "restart_places_lost_by_pitting": restart_cost,
        "lap_five_places_lost_by_pitting": final_cost,
        "recovered_rejoin_cost": final_cost <= 0,
    }


def synthetic_five_laps(*, assume_pit_feasible):
    """Create paired alternatives from explicitly invented inputs."""
    if not assume_pit_feasible:
        raise ValueError("A permitted and executable optional stop must be assumed explicitly")
    stay_tyres = TyreState("hard", 6)
    pit_tyres = TyreState("medium", 0, DEFAULT_GAIN_MS, WARMUP_MS)
    return {
        "scope": "Synthetic six-car restart and five green laps",
        "drivers": DRIVERS,
        "stay_tyres": stay_tyres,
        "pit_tyres": pit_tyres,
        "assumed": {
            "rival_virtual_exit_crossing_s": {car: time / 1000 for car, time in RIVAL_EXIT_MS.items()},
            "subject_stay_virtual_exit_crossing_s": STAY_EXIT_MS / 1000,
            "neutralized_transit_to_restart_s": SC_TRANSIT_MS / 1000,
            "rival_and_stay_free_lap_s": BASE_LAP_MS / 1000,
            "minimum_gap_s": HEADWAY_MS / 1000,
            "continuation": (
                "All six fictional cars share one lap. A permitted, executable tyre change is assumed. "
                "Both branches run five uninterrupted green laps with no further stops or degradation. "
                "The fictional group has already fulfilled its tyre obligations."
            ),
        },
    }
