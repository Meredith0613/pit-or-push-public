"""Sweep independent fictional pit-loss and pace assumptions."""

from dataclasses import replace

from .green_laps import SUBJECT, synthetic_five_laps, compare_branches


PIT_LOSSES_MS = range(0, 14_001, 250)
PACE_GAINS_MS = range(0, 2_501, 250)
LABEL = (
    "Illustrative conditional simulation — six fictional cars; "
    "not a historical forecast or validation result."
)
OUTCOMES = {
    "Pit finishes ahead": "#B74E41",
    "Equal scenario rank": "#E9D9C6",
    "Stay finishes ahead": "#356C78",
    "Withheld": "#777780",
}


def lap_five_result(branch):
    finish = branch["laps"][-1]
    crossing_s = next(row["crossing_s"] for row in finish["field"] if row["car"] == SUBJECT)
    return finish["subject_group_rank"], crossing_s


def sweep(assume_pit_feasible):
    """Use the existing scenario defaults and vary just loss and fresh pace."""
    prototype = synthetic_five_laps(assume_pit_feasible=assume_pit_feasible)
    stay_tyres, pit_tyres = prototype["stay_tyres"], prototype["pit_tyres"]
    reference = compare_branches(0, stay_tyres, stay_tyres)
    reference_stay_rank, reference_stay_time = lap_five_result(reference["stay"])

    rows = []
    for gain in PACE_GAINS_MS:
        for loss in PIT_LOSSES_MS:
            row = {
                "pit_loss_s": loss / 1000,
                "fresh_tyre_gain_s_per_lap": gain / 1000,
                "status": "available",
                "outcome": None,
                "stay_rank_lap_5": reference_stay_rank,
                "pit_rank_lap_5": None,
                "pit_minus_stay_rank": None,
                "stay_crossing_lap_5_s": reference_stay_time,
                "pit_crossing_lap_5_s": None,
                "pit_minus_stay_elapsed_s": None,
                "withheld_reason": None,
            }
            try:
                pair = compare_branches(loss, stay_tyres, replace(pit_tyres, pace_gain_ms=gain))
            except ValueError as exc:
                row.update(status="withheld", outcome="Withheld", withheld_reason=str(exc))
            else:
                stay_rank, stay_time = lap_five_result(pair["stay"])
                pit_rank, pit_time = lap_five_result(pair["pit"])
                delta = pit_rank - stay_rank
                if delta < 0:
                    outcome = "Pit finishes ahead"
                elif delta > 0:
                    outcome = "Stay finishes ahead"
                else:
                    outcome = "Equal scenario rank"
                row.update(
                    outcome=outcome,
                    stay_rank_lap_5=stay_rank,
                    pit_rank_lap_5=pit_rank,
                    pit_minus_stay_rank=delta,
                    stay_crossing_lap_5_s=stay_time,
                    pit_crossing_lap_5_s=pit_time,
                    pit_minus_stay_elapsed_s=round(pit_time - stay_time, 3),
                )
            rows.append(row)
    return rows, prototype["assumed"], pit_tyres
