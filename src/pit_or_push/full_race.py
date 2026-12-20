"""Conditional green continuations through a declared finish."""

from dataclasses import asdict, dataclass, field

from .green_laps import (
    BASE_LAP_MS,
    WARMUP_MS,
    DRIVERS,
    HEADWAY_MS,
    PIT_LOSS_MS,
    RIVAL_EXIT_MS,
    SC_TRANSIT_MS,
    STAY_EXIT_MS,
    SUBJECT,
    TyreState,
    advance_green_lap,
    lap_state,
    validate_headway,
    validate_tyre_state,
)


DRY_COMPOUNDS = {"soft", "medium", "hard"}
FINISH_LAPS = 16
STAY_STOP_LAP = 6
SECOND_STOP_LAP = 11
GREEN_STOP_LOSS_MS = 13_500


@dataclass(frozen=True)
class PitStop:
    lap: int
    loss_ms: int
    tyre_set: str


@dataclass(frozen=True)
class TyrePlan:
    starting_set: str
    tyre_sets: dict[str, TyreState]
    compounds_used: set[str]
    stops: tuple[PitStop, ...]
    degradation_ms_per_lap: dict[str, int] = field(default_factory=dict)


def _validate_plan(finish_lap, plan):
    starting_set, tyre_sets, stops = plan.starting_set, plan.tyre_sets, plan.stops
    if starting_set not in tyre_sets:
        raise ValueError("The scenario needs a known starting tyre set")
    if not (plan.compounds_used | {tyres.compound for tyres in tyre_sets.values()}) <= DRY_COMPOUNDS:
        raise ValueError("Only uninterrupted dry scenarios are supported")
    for tyres in tyre_sets.values():
        validate_tyre_state(tyres)
    degradation = plan.degradation_ms_per_lap
    if degradation.keys() - tyre_sets.keys() or any(
        type(rate) is not int or rate < 0 for rate in degradation.values()
    ):
        raise ValueError("Degradation requires known tyre sets and nonnegative integer rates")
    scheduled = {stop.lap: stop for stop in stops}
    if len(scheduled) != len(stops) or any(not 0 <= lap < finish_lap for lap in scheduled):
        raise ValueError("Schedule at most one stop per lap, before the finish")
    stop_sets = {stop.tyre_set for stop in stops}
    if not stop_sets <= tyre_sets.keys() or starting_set in stop_sets or len(stop_sets) != len(stops):
        raise ValueError("Every stop needs a distinct available replacement tyre set")
    if any(stop.loss_ms <= 0 for stop in stops):
        raise ValueError("Every planned stop needs a positive net pit loss")
    driven_sets = stop_sets if 0 in scheduled else stop_sets | {starting_set}
    compounds = plan.compounds_used | {tyre_sets[set_id].compound for set_id in driven_sets}
    if len(compounds) < 2:
        raise ValueError("The plan does not fulfill the scenario's two-fictional two-dry-compound requirement")
    return scheduled, compounds


def _project_plan(finish_lap, plans, schedules, compounds, *, crossings, cutoff_ms=None, allow_rival_response=False):
    tyre_sets = {car: plan.tyre_sets for car, plan in plans.items()}
    fitted = {car: plan.starting_set for car, plan in plans.items()}
    ages = {car: tyre_sets[car][set_id].age_laps for car, set_id in fitted.items()}
    warmup_pending = set(fitted) if cutoff_ms is None else set()
    rivals = plans.keys() - {SUBJECT}

    order = sorted(crossings, key=crossings.__getitem__)
    laps = []
    for lap in range(finish_lap + 1):
        check = None
        driven_sets = {}
        if lap:
            pace_gains = {}
            for car, set_id in fitted.items():
                tyres = tyre_sets[car][set_id]
                warmup = tyres.first_lap_warmup_ms if car in warmup_pending else 0
                # The age counts completed laps on the fitted set before this lap.
                degradation = ages[car] * plans[car].degradation_ms_per_lap.get(set_id, 0)
                pace_gains[car] = tyres.pace_gain_ms - warmup - degradation
                ages[car] += 1
            order, crossings, check = advance_green_lap(
                lap, order, crossings, pace_gains.pop(SUBJECT), rival_pace_gains=pace_gains,
                allow_rival_response=allow_rival_response,
            )
            if cutoff_ms is not None and min(crossings.values()) <= cutoff_ms:
                raise ValueError(f"Projected lap {lap} crosses at or before the forecast cutoff")
            if cutoff_ms is not None and lap == 1 and check["passed_car"]:
                raise ValueError("First projected lap needs a pass that cannot be placed after the cutoff")
            driven_sets = fitted.copy()
            warmup_pending.clear()

        events = {}
        try:
            stops = {car: schedule[lap] for car, schedule in schedules.items() if lap in schedule}
            if stops:
                # A pit crossing sort must not mask an unsupported on-track pass.
                validate_headway([crossings[car] for car in order])
                before = order
                for car, stop in stops.items():
                    crossings[car] += stop.loss_ms
                    fitted[car] = stop.tyre_set
                    ages[car] = tyre_sets[car][stop.tyre_set].age_laps
                    warmup_pending.add(car)
                order = sorted(crossings, key=crossings.__getitem__)
                events = {
                    car: {
                        "loss_s": stop.loss_ms / 1000,
                        "rank_before_stop": before.index(car) + 1,
                        "rank_after_rejoin": order.index(car) + 1,
                    }
                    for car, stop in stops.items()
                }
            state = lap_state(lap, order, crossings, check)
        except ValueError as exc:
            raise ValueError(f"Lap {lap}: {exc}") from exc
        state.update(
            tyre_set_driven=driven_sets.get(SUBJECT),
            tyre_set_after_crossing=fitted[SUBJECT],
            tyre_age_after_crossing_laps=ages[SUBJECT],
            stop=events.get(SUBJECT),
        )
        if rivals:
            state["rival_tyres"] = {
                car: {
                    "tyre_set_driven": driven_sets.get(car),
                    "tyre_set_after_crossing": fitted[car],
                    "tyre_age_after_crossing_laps": ages[car],
                    "stop": events.get(car),
                }
                for car in RIVAL_EXIT_MS if car in rivals
            }
        laps.append(state)

    rank = laps[-1]["subject_group_rank"]
    result = {
        "finish_group_rank": rank,
        "finish_crossing_s": laps[-1]["field"][rank - 1]["crossing_s"],
        "dry_compounds_used": sorted(compounds[SUBJECT]),
        "laps": laps,
    }
    if rivals:
        result["finish_order"] = [row["car"] for row in laps[-1]["field"]]
    return result


def _prepare_rival_schedules(finish_lap, rivals):
    rival_schedules = {}
    rival_compounds = {}
    for car, plan in rivals.items():
        if car not in RIVAL_EXIT_MS:
            raise ValueError(f"Unknown rival car {car}")
        if any(stop.lap == 0 for stop in plan.stops):
            raise ValueError(f"Rival car {car} may stop only after the restart")
        try:
            rival_schedules[car], rival_compounds[car] = _validate_plan(finish_lap, plan)
        except ValueError as exc:
            raise ValueError(f"Rival car {car} plan withheld: {exc}") from exc
    return rival_schedules, rival_compounds


def _project_restart_plan(finish_lap, plan, rivals, rival_schedules, rival_compounds, *, allow_rival_response=False):
    schedule, compounds = _validate_plan(finish_lap, plan)
    arrivals = {**RIVAL_EXIT_MS, SUBJECT: STAY_EXIT_MS}
    restart_crossings = {car: time + SC_TRANSIT_MS for car, time in arrivals.items()}
    return _project_plan(
        finish_lap,
        {**rivals, SUBJECT: plan},
        {**rival_schedules, SUBJECT: schedule},
        {**rival_compounds, SUBJECT: compounds},
        crossings=restart_crossings,
        allow_rival_response=allow_rival_response,
    )


def compare_to_finish(
    *,
    finish_lap: int,
    starting_set: str,
    tyre_sets: dict[str, TyreState],
    compounds_used: set[str],
    stay_stops: tuple[PitStop, ...],
    pit_stops: tuple[PitStop, ...],
    assume_pit_feasible: bool,
    rival_plans: dict[str, TyrePlan] | None = None,
):
    """Compare explicit Cedar plans under the same declared rival policies.

    Lap zero is the restart. Later stops apply a net loss at the end of the
    specified green lap. The new set affects pace from the next lap onward.
    Undeclared rivals hold base pace and are assumed to have met their tyre
    obligations. Withhold when prescribed trajectories need a rival pass.
    """
    if not assume_pit_feasible:
        raise ValueError("The planned tyre changes must be assumed permitted and executable")
    if finish_lap <= 0:
        raise ValueError("The scenario needs a positive finish lap")
    if not any(stop.lap == 0 for stop in pit_stops) or any(stop.lap == 0 for stop in stay_stops):
        raise ValueError("Only the pit plan must stop at the restart checkpoint")
    rivals = rival_plans or {}
    rival_schedules, rival_compounds = _prepare_rival_schedules(finish_lap, rivals)

    branches = {}
    for name, stops in (("stay", stay_stops), ("pit", pit_stops)):
        try:
            plan = TyrePlan(starting_set, tyre_sets, compounds_used, stops)
            branches[name] = _project_restart_plan(finish_lap, plan, rivals, rival_schedules, rival_compounds)
        except ValueError as exc:
            raise ValueError(f"{name.capitalize()} plan withheld: {exc}") from exc
    stay, pit = branches["stay"], branches["pit"]
    return {
        **branches,
        "finish_rank_difference_pit_minus_stay": pit["finish_group_rank"] - stay["finish_group_rank"],
        "finish_elapsed_difference_s_pit_minus_stay": round(pit["finish_crossing_s"] - stay["finish_crossing_s"], 3),
    }


def strategy_search_example(*, assume_pit_feasible, soft_degradation_ms_per_lap=0, allow_rival_response=False):
    """Compare both initial actions over the same finite set of complete plans."""
    if not assume_pit_feasible:
        raise ValueError("The planned tyre changes must be assumed permitted and executable")
    if type(soft_degradation_ms_per_lap) is not int or soft_degradation_ms_per_lap < 0:
        raise ValueError("The assumed soft degradation rate must be a nonnegative integer")
    finish_lap = FINISH_LAPS
    green_stop_loss_ms = GREEN_STOP_LOSS_MS
    tyre_sets = {
        "hard-used": TyreState("hard", 6),
        "medium-new": TyreState("medium", 0, 600, WARMUP_MS),
        "soft-new": TyreState("soft", 0, 1_100, WARMUP_MS),
    }
    rival_plans = {
        car: TyrePlan("hard-used", {"hard-used": TyreState("hard", 7)}, {"hard", "medium"}, ())
        for car in RIVAL_EXIT_MS
    }
    rival_schedules, rival_compounds = _prepare_rival_schedules(finish_lap, rival_plans)
    set_choices = (
        ("medium-new",),
        ("soft-new",),
        ("medium-new", "soft-new"),
        ("soft-new", "medium-new"),
    )
    cases = []
    for restart_loss_ms in (PIT_LOSS_MS, green_stop_loss_ms):
        candidates = []
        for action, first_lap, first_loss_ms in (("pit", 0, restart_loss_ms), ("stay", STAY_STOP_LAP, green_stop_loss_ms)):
            slots = ((first_lap, first_loss_ms), (SECOND_STOP_LAP, green_stop_loss_ms))
            for choice in set_choices:
                stops = tuple(
                    PitStop(lap, loss, tyre_set)
                    for (lap, loss), tyre_set in zip(slots[:len(choice)], choice, strict=True)
                )
                candidate = {
                    "id": "-".join((action, *(tyre_sets[set_id].compound for set_id in choice))),
                    "initial_action": action,
                    "stops": [
                        {"green_lap": stop.lap, "net_loss_s": stop.loss_ms / 1000, "tyre_set": stop.tyre_set}
                        for stop in stops
                    ],
                }
                try:
                    projection = _project_restart_plan(
                        finish_lap, TyrePlan(
                            "hard-used", tyre_sets, {"hard"}, stops,
                            degradation_ms_per_lap={"soft-new": soft_degradation_ms_per_lap},
                        ),
                        rival_plans, rival_schedules, rival_compounds,
                        allow_rival_response=allow_rival_response,
                    )
                except ValueError as exc:
                    candidate.update(status="withheld", reason=str(exc))
                else:
                    candidate.update(
                        status="projected",
                        restart_group_rank=projection["laps"][0]["subject_group_rank"],
                        finish_group_rank=projection["finish_group_rank"],
                        finish_crossing_s=projection["finish_crossing_s"],
                        finish_order=projection["finish_order"],
                        dry_compounds_used=projection["dry_compounds_used"],
                    )
                    if allow_rival_response:
                        candidate["rival_responses"] = [
                            {"green_lap": lap["green_laps_completed"], **lap["subject_pass_check"]["rival_response"]}
                            for lap in projection["laps"][1:] if "rival_response" in lap["subject_pass_check"]
                        ]
                candidates.append(candidate)
        cases.append({"restart_pit_loss_s": restart_loss_ms / 1000, **_rank_strategy_candidates(candidates)})
    report = {
        "scope": "Illustrative full-race strategy comparison within an assumed six-car group",
        "selected_car": SUBJECT,
        "drivers": DRIVERS,
        "finish_after_green_laps": finish_lap,
        "assumptions": {
            "clock": "Seconds from the common virtual pit exit. Lap zero is the restart crossing.",
            "restart_transit_s": SC_TRANSIT_MS / 1000,
            "virtual_exit_crossings_s_before_stops": {
                car: time / 1000 for car, time in {**RIVAL_EXIT_MS, SUBJECT: STAY_EXIT_MS}.items()
            },
            "conditions": "Dry green running to the finish on the same lap. Cars outside the group do not interact.",
            "feasibility": "Assume staying out at the restart is legal and every listed stop is permitted and executable.",
            "starting_set": "hard-used",
            "subject_tyre_sets": {set_id: asdict(tyres) for set_id, tyres in tyre_sets.items()},
            "base_free_lap_s": BASE_LAP_MS / 1000,
            "rivals": (
                "All five rivals hold the shared baseline free pace. "
                "They make no further stops and have fulfilled the fictional two-compound rule."
            ),
            "passing": (
                f"Cedar may pass after catching, at most once per lap, with {HEADWAY_MS / 1000:g} s headway."
            ),
            "pace": "A stop affects free pace from the next lap. Each new set has a one-lap warm-up and no degradation.",
            "ranking": "Compare finish rank among supported candidates. Equal ranks tie regardless of crossing time.",
            "sensitivity": "Only Cedar's lap-zero stop loss changes. Both cases are deterministic.",
        },
        "cases": cases,
    }
    if soft_degradation_ms_per_lap:
        report["assumptions"].update(
            soft_degradation_ms_per_tyre_lap=soft_degradation_ms_per_lap,
            pace=(
                "A stop affects free pace from the next lap. Each new set has a one-lap warm-up. "
                "For Cedar's softs, each completed tyre lap reduces free-pace gain by the assumed rate. "
                "Hard and medium free pace stay constant."
            ),
        )
    if allow_rival_response:
        report["assumptions"]["passing"] = (
            "Cedar or their immediate follower may pass after catching, with a maximum of one pass "
            f"involving Cedar per lap and {HEADWAY_MS / 1000:g} s headway. "
            "A follower that cannot clear Cedar waits behind, carrying its delay forward. "
            "Rival free pace and pit schedules stay fixed. "
            "Rival-to-rival passing and cascading spacing conflicts are withheld."
        )
    return report


def _rank_strategy_candidates(candidates):
    supported = [candidate for candidate in candidates if candidate["status"] == "projected"]
    best_ranks = {
        action: min(
            (candidate["finish_group_rank"] for candidate in supported if candidate["initial_action"] == action),
            default=None,
        )
        for action in ("pit", "stay")
    }
    best_rank = min((candidate["finish_group_rank"] for candidate in supported), default=None)
    pit_rank, stay_rank = best_ranks["pit"], best_ranks["stay"]
    if pit_rank is None or stay_rank is None:
        preference = "withheld"
    elif pit_rank == stay_rank:
        preference = "equal_best_rank"
    else:
        preference = "pit" if pit_rank < stay_rank else "stay"
    return {
        "best_supported_rank_by_action": best_ranks,
        "initial_action_comparison": preference,
        "best_supported_candidates": [
            candidate["id"] for candidate in supported if candidate["finish_group_rank"] == best_rank
        ],
        "candidates": candidates,
    }
