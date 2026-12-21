"""Interactive synthetic motorsport strategy scenarios."""

from dataclasses import replace
from pathlib import Path
from textwrap import fill

import pandas as pd
import streamlit as st

from pit_or_push.decision_boundary import (
    LABEL, OUTCOMES, PACE_GAINS_MS, PIT_LOSSES_MS, lap_five_result, sweep,
)
from pit_or_push.finish_distribution import conditional_finish_distribution
from pit_or_push.full_race import FINISH_LAPS, STAY_STOP_LAP
from pit_or_push.green_laps import DEFAULT_GAIN_MS, DRIVERS, PIT_LOSS_MS, SUBJECT, synthetic_five_laps, compare_branches


PIT_COLOR = OUTCOMES["Pit finishes ahead"]
STAY_COLOR = OUTCOMES["Stay finishes ahead"]
PRESETS = {
    "Cheap stop": (1.0, 1.25),
    "Borderline": (3.75, 1.25),
    "Expensive stop": (10.0, 1.25),
}
TYRE_COLORS = {"hard": "#DDD1C2", "medium": "#D6A54C", "soft": PIT_COLOR}
# An original stylized top-down car silhouette for native chart markers.
CAR_MARKER = "path://M0 3 L4 3 L4 7 L9 7 L9 2 L15 2 L15 7 L24 7 L24 4 L30 4 L30 8 L38 8 L42 10 L38 12 L30 12 L30 16 L24 16 L24 13 L15 13 L15 18 L9 18 L9 13 L4 13 L4 17 L0 17 Z"


@st.cache_data(show_spinner=False)
def demo_inputs():
    rows, assumptions, pit_tyres = sweep(assume_pit_feasible=True)
    stay_tyres = synthetic_five_laps(assume_pit_feasible=True)["stay_tyres"]
    return rows, assumptions, stay_tyres, pit_tyres


def apply_preset(loss, gain):
    st.session_state["five_lap_pit_loss"] = loss
    st.session_state["five_lap_gain"] = gain
    # A preset takes priority over selection state left by a previously displayed chart.
    st.session_state["_preset_applied"] = True


def show_assumptions(assumptions, stay_tyres, pit_tyres):
    st.subheader("Scenario assumptions")
    feasible = st.checkbox(
        "Assume a permitted, executable pit stop", value=True, key="five_lap_feasible", persist_state="session",
    )
    with st.container(horizontal=True, gap="xsmall"):
        for label, (loss, gain) in PRESETS.items():
            st.button(label, key=f"preset_{label}", on_click=apply_preset, args=(loss, gain),
                      disabled=not feasible, help=f"{loss:g} s loss · {gain:g} s/lap gain")
    pit_loss = st.slider(
        "Net pit loss (s)", min(PIT_LOSSES_MS) / 1000, max(PIT_LOSSES_MS) / 1000,
        step=PIT_LOSSES_MS.step / 1000, format="%.2f", disabled=not feasible,
        help="Adds time to Cedar's pit-branch crossing at the virtual pit exit.",
        key="five_lap_pit_loss", persist_state="session",
    )
    gain = st.slider(
        "Fresh-tyre pace gain (s/lap)", min(PACE_GAINS_MS) / 1000, max(PACE_GAINS_MS) / 1000,
        step=PACE_GAINS_MS.step / 1000, format="%.2f", disabled=not feasible,
        help="Reduces the pit-branch lap time each lap. The first green lap also has a warm-up penalty.",
        key="five_lap_gain", persist_state="session",
    )
    st.markdown(
        f"**Stay** · {stay_tyres.age_laps}-lap-old {stay_tyres.compound}s at restart  \n"
        f"**Pit** · {pit_tyres.age_laps}-lap-old {pit_tyres.compound}s at restart  \n"
        f"**Warm-up** · +{pit_tyres.first_lap_warmup_ms / 1000:g} s on the first pit-branch green lap  \n"
        f"**Safety Car** · {assumptions['neutralized_transit_to_restart_s']:g} s to the restart line  \n"
        f"**Traffic** · Fixed rivals. Cedar can pass once per lap after catching, with "
        f"{assumptions['minimum_gap_s']:g} s clearance"
    )
    with st.expander("Field, tyres and continuation"):
        rivals = ", ".join(DRIVERS[car] for car in assumptions["rival_virtual_exit_crossing_s"])
        st.markdown(
            f"The five modeled rivals are {rivals}. They follow the same trajectories in both branches "
            f"and share the {assumptions['rival_and_stay_free_lap_s']:g} s baseline lap with the stay branch."
        )
        st.markdown(
            "All six fictional cars are on the same lap. Any other cars "
            "are outside the comparison. The Safety Car transit preserves the modeled rejoin order."
        )
        st.markdown(assumptions["continuation"])
        st.caption("Pit availability and executable stops are assumptions of this fictional scenario.")
    return feasible, pit_loss, gain


def boundary_key(selection):
    # A new selection or slider value replaces the chart's previous selection state.
    if selection is None:
        return "decision_boundary_disabled"
    loss, gain = selection
    return f"decision_boundary_{round(loss * 1000)}_{round(gain * 1000)}"


def apply_boundary_selection(rows):
    """Read the previous chart widget before rendering either scenario slider."""
    st.session_state.setdefault("five_lap_pit_loss", PIT_LOSS_MS / 1000)
    st.session_state.setdefault("five_lap_gain", DEFAULT_GAIN_MS / 1000)
    if st.session_state.pop("_preset_applied", False):
        return
    if not st.session_state.get("five_lap_feasible", True):
        return
    current = (st.session_state["five_lap_pit_loss"], st.session_state["five_lap_gain"])
    event = st.session_state.get(boundary_key(current), {})
    selected = event.get("selection", {}).get("selected", [])
    if len(selected) != 1 or selected[0].get("series_index") != 0:
        return
    indices = selected[0].get("data_indices", [])
    if len(indices) != 1 or type(indices[0]) is not int or not 0 <= indices[0] < len(rows):
        return
    row = rows[indices[0]]
    st.session_state["five_lap_pit_loss"] = row["pit_loss_s"]
    st.session_state["five_lap_gain"] = row["fresh_tyre_gain_s_per_lap"]


def show_boundary(rows, selection, *, draw_marker=True):
    codes = {outcome: index for index, outcome in enumerate(OUTCOMES)}
    data = pd.DataFrame([
        {
            "loss": f"{row['pit_loss_s']:.2f}",
            "gain": f"{row['fresh_tyre_gain_s_per_lap']:.2f}",
            "code": codes[row["outcome"]],
            "cell": f"{row['pit_loss_s']:.2f} / {row['fresh_tyre_gain_s_per_lap']:.2f}",
            "detail": (
                fill(f"Withheld: {row['withheld_reason']}", width=36) if row["status"] == "withheld" else
                f"Stay P{row['stay_rank_lap_5']} · Pit P{row['pit_rank_lap_5']}\n"
                f"Pit − stay rank {row['pit_minus_stay_rank']:+d}\n"
                f"Pit − stay elapsed {row['pit_minus_stay_elapsed_s']:+.3f} s"
            ),
        }
        for row in rows
    ])
    heatmap = {
        "type": "heatmap", "name": "Decision boundary",
        "encode": {"x": "loss", "y": "gain", "value": "code", "itemId": "cell", "itemName": "cell"},
        "selectedMode": "single" if selection is not None else False,
    }
    series = [heatmap]
    if selection is not None and draw_marker:
        pit_loss, gain = selection
        series.append({
            "type": "scatter", "data": [[f"{pit_loss:.2f}", f"{gain:.2f}"]],
            "silent": True, "tooltip": {"show": False}, "symbolSize": 12, "z": 10,
            "itemStyle": {"color": "white", "borderColor": "#172736", "borderWidth": 2, "opacity": 1},
        })
    st.echarts_chart(
        {
            "dataset": {"source": data},
            "grid": {"left": 62, "right": 14, "top": 65, "bottom": 53},
            "xAxis": {"type": "category", "name": "Net pit loss (s)", "nameLocation": "middle", "nameGap": 32,
                      "data": list(dict.fromkeys(data["loss"])), "axisLabel": {"interval": 7}},
            "yAxis": {"type": "category", "name": "Fresh gain (s/lap)", "nameLocation": "middle", "nameGap": 43,
                      "data": list(dict.fromkeys(data["gain"])), "axisLabel": {"interval": 1}},
            "tooltip": {
                "trigger": "item", "renderMode": "richText", "confine": True,
                "formatter": "Pit loss {@loss} s\nFresh gain {@gain} s/lap\n{@detail}",
            },
            "visualMap": {
                "type": "piecewise", "dimension": 2, "seriesIndex": 0, "orient": "horizontal",
                "top": 10, "left": "center", "selectedMode": False, "itemWidth": 12, "itemHeight": 12,
                "pieces": [
                    {"value": codes[name], "label": label, "color": color}
                    for (name, color), label in zip(OUTCOMES.items(), ("Pit ahead", "Equal rank", "Stay ahead", "Withheld"), strict=True)
                ],
                "textStyle": {"fontSize": 11},
            },
            "series": series,
        },
        height=330, key=boundary_key(selection), on_select="rerun" if selection is not None else "ignore",
        alt="Select a pit-loss and fresh-tyre-gain cell for the fifth-green-lap group comparison. Sliders provide the same selection.",
    )


def show_boundary_explanation(rows, current, pair):
    reference = next(row for row in rows if row["pit_loss_s"] == PIT_LOSS_MS / 1000 and row["fresh_tyre_gain_s_per_lap"] == DEFAULT_GAIN_MS / 1000)
    pit_loss, gain = current["pit_loss_s"], current["fresh_tyre_gain_s_per_lap"]
    changes = []
    if pit_loss != reference["pit_loss_s"]:
        changes.append(f"pit loss {reference['pit_loss_s']:g} → {pit_loss:g} s changes the time added at rejoin")
    if gain != reference["fresh_tyre_gain_s_per_lap"]:
        changes.append(f"fresh gain {reference['fresh_tyre_gain_s_per_lap']:g} → {gain:g} s/lap changes free pace after warm-up")
    if changes:
        combined = " Both assumptions changed together." if len(changes) == 2 else ""
        st.write(
            f"Compared with the default setting, {'; '.join(changes)}.{combined} "
            f"Pit group rank P{reference['pit_rank_lap_5']} → P{current['pit_rank_lap_5']}; "
            f"pit − stay elapsed {reference['pit_minus_stay_elapsed_s']:+.3f} → {current['pit_minus_stay_elapsed_s']:+.3f} s. "
        )
    st.caption(
        f"Cedar rejoins at P{pair['pit']['laps'][0]['subject_group_rank']} when pitting and "
        f"reaches P{current['pit_rank_lap_5']} after five green laps. "
        "The stay trajectory is fixed; each modeled pass requires catching and clearance."
    )


def show_lap_replay(pair, selection):
    """Animate the six crossings already computed by the shared five-lap engine."""
    laps = pair["stay"]["laps"]
    frames = [
        {"series": [
            {"data": [[f"P{pair[action]['laps'][index]['subject_group_rank']}", label]]}
            for action, label in (("pit", "Pit now"), ("stay", "Stay out"))
        ]}
        for index in range(len(laps))
    ]
    st.subheader("Lap-by-lap replay")
    st.caption("Press play or select a lap to compare Cedar's group positions at each modeled scoring line.")
    st.echarts_chart(
        {
            "timeline": {
                "axisType": "category", "autoPlay": False, "loop": False, "playInterval": 900,
                "bottom": 4, "left": 16, "right": 16,
                "data": ["Restart" if index == 0 else f"Lap {index}" for index in range(len(laps))],
            },
            "grid": {"top": 10, "left": 85, "right": 35, "bottom": 76},
            "xAxis": {"type": "category", "data": [f"P{rank}" for rank in range(1, len(DRIVERS) + 1)]},
            "yAxis": {"type": "category", "data": ["Stay out", "Pit now"]},
            "tooltip": {"trigger": "item", "confine": True, "renderMode": "richText"},
            "series": [
                {"type": "scatter", "name": label, "symbol": CAR_MARKER, "symbolSize": [38, 18],
                 "itemStyle": {"color": color}, "data": []}
                for label, color in (("Pit now", PIT_COLOR), ("Stay out", STAY_COLOR))
            ],
            "options": frames,
        },
        height=220, key=f"replay_{boundary_key(selection)}",
        alt="Play or step through Cedar's simulated pit and stay positions from restart through lap five. The rank table below contains the same values.",
    )


def show_pair(pair, selection, rows, current):
    stay, pit = pair["stay"], pair["pit"]
    stay_rank, stay_time = lap_five_result(stay)
    pit_rank, pit_time = lap_five_result(pit)
    rank_delta = pit_rank - stay_rank
    elapsed_delta = pit_time - stay_time
    if rank_delta < 0:
        st.markdown("**Pit finishes ahead in group rank**")
    elif rank_delta > 0:
        st.markdown("**Stay finishes ahead in group rank**")
    else:
        st.markdown("**Equal group rank**")

    stay_col, pit_col, time_col = st.columns(3)
    for column, action, branch, rank in (
        (stay_col, "Stay out", stay, stay_rank), (pit_col, "Pit now", pit, pit_rank),
    ):
        start_rank = branch["laps"][0]["subject_group_rank"]
        with column:
            st.metric(action, f"P{rank}", border=True)
            st.caption(f"Finish rank after five green laps · P{start_rank} at virtual rejoin and restart")
    with time_col:
        st.metric("Pit − stay elapsed time", f"{elapsed_delta:+.3f} s", border=True)
        st.caption("At the fifth green-lap crossing · negative means pit crosses sooner")

    with st.container(border=True):
        st.markdown("**What changed the decision?**")
        show_boundary_explanation(rows, current, pair)

    show_lap_replay(pair, selection)

    with st.expander("Lap-by-lap ranks and passes"):
        lap_rows = []
        for stay_lap, pit_lap in zip(stay["laps"], pit["laps"], strict=True):
            lap = pit_lap["green_laps_completed"]
            stay_pass = (stay_lap["subject_pass_check"] or {}).get("passed_car")
            pit_pass = (pit_lap["subject_pass_check"] or {}).get("passed_car")
            lap_rows.append({
                "Lap": str(lap) if lap else "Restart",
                "Stay rank": f"P{stay_lap['subject_group_rank']}",
                "Stay passed": DRIVERS[stay_pass] if stay_pass else "—",
                "Pit rank": f"P{pit_lap['subject_group_rank']}",
                "Pit passed": DRIVERS[pit_pass] if pit_pass else "—",
            })
        st.dataframe(lap_rows, hide_index=True, alt="Stay and pit ranks and passes at each modeled green lap.")


def show_five_lap_strategy():
    st.markdown("**Juniper Circuit · Cedar · fictional restart**")
    st.caption(LABEL)
    rows, assumptions, stay_tyres, pit_tyres = demo_inputs()
    apply_boundary_selection(rows)

    chart, controls = st.columns([2.1, 1], gap="medium")
    with controls:
        with st.container(border=True):
            feasible, pit_loss, gain = show_assumptions(assumptions, stay_tyres, pit_tyres)
    selected = next((row for row in rows if row["pit_loss_s"] == pit_loss and row["fresh_tyre_gain_s_per_lap"] == gain), None)
    with chart:
        st.subheader("Decision boundary")
        st.caption("Each cell is an individual assumed setting. Select a cell or use the sliders; the circle marks the current setting.")
        show_boundary(rows, (pit_loss, gain) if feasible else None, draw_marker=selected is not None)

    st.subheader("Paired strategy outputs")
    if not feasible:
        st.info("Enable the pit feasibility assumption to compare the selected branches.")
    elif selected is None:
        st.warning("Comparison withheld. Select an assumption pair on the declared scenario grid.")
    else:
        try:
            pair = compare_branches(
                round(pit_loss * 1000),
                stay_tyres,
                replace(pit_tyres, pace_gain_ms=round(gain * 1000)),
            )
        except ValueError as exc:
            st.warning(f"Comparison withheld. {exc}.")
        else:
            show_pair(pair, (pit_loss, gain), rows, selected)



@st.cache_data(show_spinner=False)
def full_race_inputs():
    return conditional_finish_distribution(assume_pit_feasible=True)


def plan_tyres(plan):
    return " → ".join(stop["tyre_set"].split("-")[0].capitalize() for stop in plan["stop_schedule"])


def plan_schedule(plan):
    return " · ".join(
        f"{stop['tyre_set'].split('-')[0].capitalize()} at "
        f"{'restart' if not stop['green_lap'] else 'end of green lap ' + str(stop['green_lap'])}"
        for stop in plan["stop_schedule"]
    )


def bounded_value(driver, field, spec):
    value = driver[field]
    if value is not None:
        return format(value, spec)
    low, high = driver[f"{field}_bounds"]
    return f"{low:{spec}} to {high:{spec}}"


def show_rank_distributions(pit, stay):
    pit_driver, stay_driver = pit["drivers"][SUBJECT], stay["drivers"][SUBJECT]
    rank_difference = pit_driver["expected_group_rank"] - stay_driver["expected_group_rank"]
    st.metric("Pit − stay expected rank", f"{rank_difference:+.1f}", border=True)
    st.caption("Lower expected rank is better. A negative difference favors pit on this metric.")
    data = pd.DataFrame({
        "Group rank": [f"P{rank}" for rank in pit_driver["rank_probabilities"]],
        "Pit now": list(pit_driver["rank_probabilities"].values()),
        "Stay out": list(stay_driver["rank_probabilities"].values()),
    })
    st.echarts_chart(
        {
            "dataset": {"source": data},
            "legend": {},
            "tooltip": {"trigger": "axis", "valueFormatter": "percent"},
            "xAxis": {"type": "category"},
            "yAxis": {"type": "value", "min": 0, "max": 1, "axisLabel": {"formatter": "percent"}},
            "series": [
                {"type": "bar", "name": name, "encode": {"x": "Group rank", "y": name},
                 "itemStyle": {"color": color}}
                for name, color in (("Pit now", PIT_COLOR), ("Stay out", STAY_COLOR))
            ],
        },
        height=320,
        key="full_race_rank_chart",
        alt=(
            f"Cedar's selected finish-rank distributions average {pit_driver['expected_group_rank']:.1f} "
            f"for pit and {stay_driver['expected_group_rank']:.1f} for stay across the equal-weight settings."
        ),
    )


def plan_stints(plan, starting_set):
    """Translate stop boundaries into completed green laps on each compound."""
    stints = []
    fitted, previous = starting_set, 0
    for stop in plan["stop_schedule"]:
        lap = stop["green_lap"]
        if lap > previous:
            stints.append((fitted.split("-")[0], lap - previous))
        fitted, previous = stop["tyre_set"], lap
    stints.append((fitted.split("-")[0], FINISH_LAPS - previous))
    return stints


def show_tyre_timeline(pit, stay, starting_set):
    st.subheader("Tyre timelines")
    st.caption("A stop at lap zero fits tyres before the first green lap; later stops fit tyres after that lap.")
    stints = [plan_stints(plan, starting_set) for plan in (stay, pit)]
    series = []
    for index in range(max(map(len, stints))):
        data = []
        for strategy in stints:
            if index >= len(strategy):
                data.append(0)
                continue
            compound, length = strategy[index]
            data.append({
                "name": compound.capitalize(), "value": length,
                "itemStyle": {"color": TYRE_COLORS[compound]},
                "label": {"show": True, "position": "inside", "formatter": compound.capitalize(),
                          "color": "#FFFFFF" if compound == "soft" else "#282B30"},
            })
        series.append({"name": f"Stint {index + 1}", "type": "bar", "stack": "tyres",
                       "barMaxWidth": 32, "data": data})
    st.echarts_chart(
        {
            "grid": {"top": 10, "left": 84, "right": 30, "bottom": 48},
            "tooltip": {"trigger": "item", "renderMode": "richText", "confine": True},
            "xAxis": {"type": "value", "min": 0, "max": FINISH_LAPS, "interval": 4,
                      "name": "Green lap", "nameLocation": "middle", "nameGap": 26},
            "yAxis": {"type": "category", "data": ["Stay out", "Pit now"]},
            "series": series,
        },
        key=f"tyre_timeline_{pit['id']}_{stay['id']}", height=155,
        alt=f"Tyre stint lengths through lap {FINISH_LAPS}. Pit: {plan_schedule(pit)}. Stay: {plan_schedule(stay)}.",
    )


def show_selected_plan(plan, label, complete):
    driver = plan["drivers"][SUBJECT]
    if complete:
        st.metric(f"{label} expected group rank", f"{driver['expected_group_rank']:.1f}", border=True)
    else:
        st.markdown(f"**Expected group rank (bounds if incomplete)** · {bounded_value(driver, 'expected_group_rank', '.1f')}")
    worst = driver["worst_projected_rank"]
    st.caption(
        f"Bottom-two (P5/P6) share: {bounded_value(driver, 'bottom_two_probability', '.0%')} · "
        f"Worst projected rank: {'P' + str(worst) if worst is not None else 'unavailable'} · "
        f"Projected settings: {plan['projected_scenarios']}/{plan['declared_scenarios']}"
    )


def show_setting_contrasts(rows):
    by_setting = {(row["Restart loss (s)"], row["Soft degradation (ms/tyre lap)"]): row for row in rows}
    losses = sorted({loss for loss, _ in by_setting})
    rates = sorted({rate for _, rate in by_setting})
    start = by_setting[losses[0], rates[0]]
    st.caption("Single-assumption endpoint contrasts for the selected plans. Intermediate settings can behave differently.")
    for description, end in (
        (f"Restart loss {losses[0]:g} → {losses[-1]:g} s at {rates[0]} ms/tyre lap soft degradation",
         by_setting[losses[-1], rates[0]]),
        (f"Soft degradation {rates[0]} → {rates[-1]} ms/tyre lap at {losses[0]:g} s restart loss",
         by_setting[losses[0], rates[-1]]),
    ):
        if start["Rank difference"] is None or end["Rank difference"] is None:
            st.caption(f"{description}: comparison withheld because an endpoint is unsupported.")
        else:
            st.markdown(
                f"**{description}** · pit − stay rank {start['Rank difference']:+d} → {end['Rank difference']:+d}; "
                f"elapsed difference {start['Time difference (s)']:+.3f} → {end['Time difference (s)']:+.3f} s."
            )


def show_full_race_strategy():
    st.subheader("Full-race strategy lab")
    st.caption("Illustrative conditional simulation — six fictional cars. Shares refer only to this assumed group.")
    feasible = st.toggle(
        "Assume staying out and every listed tyre change are permitted and executable",
        value=True, key="full_race_feasible", persist_state="session",
    )
    if not feasible:
        st.info("Enable the pit feasibility assumption to compare complete plans.")
        return

    report = full_race_inputs()
    weights = report["weighting"]
    losses = " or ".join(f"{loss:g}" for loss in weights["restart_pit_loss_s"])
    rates = ", ".join(str(rate) for rate in weights["soft_degradation_ms_per_tyre_lap"])
    st.caption(
        f"{FINISH_LAPS} uninterrupted green laps · {weights['declared_scenarios']} joint settings, "
        f"{weights['weight_per_scenario']:.1%} weight each · restart loss {losses} s · "
        f"soft degradation {rates} ms per tyre lap."
    )
    with st.expander("Shared scenario assumptions"):
        assumptions = report["assumptions"]
        tyres = assumptions["subject_tyre_sets"]
        medium, soft = tyres["medium-new"], tyres["soft-new"]
        st.write(assumptions["conditions"])
        st.write(
            f"Cedar starts on used hards at {assumptions['base_free_lap_s']:g} s free pace. "
            f"The unused medium and soft have assumed initial gains of {medium['pace_gain_ms'] / 1000:g} "
            f"and {soft['pace_gain_ms'] / 1000:g} s/lap, each with a "
            f"{medium['first_lap_warmup_ms'] / 1000:g} s first-lap warm-up penalty."
        )
        st.write(assumptions["pace"])
        st.write(assumptions["rivals"])
        st.write(assumptions["passing"])

    plans = {plan["id"]: plan for plan in report["plans"]}
    comparison = report["strategy_comparison"]
    if comparison["status"] == "compared":
        best = comparison["best_complete_by_action"]
        st.markdown(
            f"**Best fixed expected group ranks** · Pit {best['pit']['expected_group_rank']:.1f}"
            f" · Stay {best['stay']['expected_group_rank']:.1f}"
        )
    else:
        st.warning(f"Overall plan comparison withheld. {comparison['reason']}.")

    st.subheader("Compare two fixed plans")
    pit_col, stay_col = st.columns(2)
    with pit_col:
        pit_id = st.segmented_control(
            "Pit at restart", [key for key, plan in plans.items() if plan["initial_action"] == "pit"],
            default="pit-soft", required=True, key="full_race_pit_plan",
            format_func=lambda key: plan_tyres(plans[key]), wrap=True, persist_state="session",
        )
        st.caption(plan_schedule(plans[pit_id]))
    with stay_col:
        stay_id = st.segmented_control(
            f"Stay to lap {STAY_STOP_LAP}", [key for key, plan in plans.items() if plan["initial_action"] == "stay"],
            default="stay-medium", required=True, key="full_race_stay_plan",
            format_func=lambda key: plan_tyres(plans[key]), wrap=True, persist_state="session",
        )
        st.caption(plan_schedule(plans[stay_id]))
    pit, stay = plans[pit_id], plans[stay_id]
    complete = pit["unsupported_probability_mass"] == stay["unsupported_probability_mass"] == 0
    with pit_col:
        show_selected_plan(pit, "Pit", complete)
    with stay_col:
        show_selected_plan(stay, "Stay", complete)
    show_tyre_timeline(pit, stay, report["assumptions"]["starting_set"])
    if not complete:
        st.warning("Selected rank distributions withheld because a setting is unsupported. Mean-rank and winner-share bounds appear below.")
    else:
        show_rank_distributions(pit, stay)

    st.subheader("Conditional winner shares")
    st.caption("Shares refer to the named group under each fixed plan. They have no empirical calibration.")
    if pit["most_likely_winners"] is not None and stay["most_likely_winners"] is not None:
        pit_winners = ", ".join(report["drivers"][car] for car in pit["most_likely_winners"])
        stay_winners = ", ".join(report["drivers"][car] for car in stay["most_likely_winners"])
        st.markdown(f"**Highest group winner share** · Pit {pit_winners} · Stay {stay_winners}")
    st.table([
        {
            "Driver": name,
            "Pit mean rank": bounded_value(pit["drivers"][car], "expected_group_rank", ".1f"),
            "Stay mean rank": bounded_value(stay["drivers"][car], "expected_group_rank", ".1f"),
            "Pit P1 share": bounded_value(pit["drivers"][car], "win_probability", ".0%"),
            "Stay P1 share": bounded_value(stay["drivers"][car], "win_probability", ".0%"),
        }
        for car, name in report["drivers"].items()
    ], hide_index=True, alt="Expected group ranks and conditional first-place shares for each named driver under both selected plans.")

    st.subheader("Complete-plan comparison")
    st.caption("P5/P6 share is the modeled weight of the bottom two group ranks. Worst rank covers projected settings.")
    st.dataframe([
        {
            "Plan": plan_schedule(plan),
            "Expected group rank": bounded_value(plan["drivers"][SUBJECT], "expected_group_rank", ".1f"),
            "P1 share": bounded_value(plan["drivers"][SUBJECT], "win_probability", ".0%"),
            "P5/P6 share": bounded_value(plan["drivers"][SUBJECT], "bottom_two_probability", ".0%"),
            "Worst rank": plan["drivers"][SUBJECT]["worst_projected_rank"],
            "Projected": f"{plan['projected_scenarios']}/{plan['declared_scenarios']}",
        }
        for plan in report["plans"]
    ], hide_index=True, alt="Eight fixed plans with expected Cedar rank, downside and scenario coverage.")

    st.subheader("Paired results by assumed setting")
    st.caption("Pit minus stay for group rank and crossing time. Negative values favor pit on the corresponding metric. Each setting retains its declared weight, including withheld cases.")
    rows = []
    for scenario in report["scenarios"]:
        candidates = {candidate["id"]: candidate for candidate in scenario["candidates"]}
        p, s = candidates[pit_id], candidates[stay_id]
        projected = p["status"] == s["status"] == "projected"
        rows.append({
            "Restart loss (s)": scenario["restart_pit_loss_s"],
            "Soft degradation (ms/tyre lap)": scenario["soft_degradation_ms_per_tyre_lap"],
            "Weight": f"{scenario['weight']:.1%}",
            "Pit rank": p["finish_group_rank"] if p["status"] == "projected" else None,
            "Stay rank": s["finish_group_rank"] if s["status"] == "projected" else None,
            "Rank difference": p["finish_group_rank"] - s["finish_group_rank"] if projected else None,
            "Time difference (s)": round(p["finish_crossing_s"] - s["finish_crossing_s"], 3) if projected else None,
            "Status": "Projected" if projected else " · ".join(
                f"{action} withheld. {candidate['reason']}"
                for action, candidate in (("Pit", p), ("Stay", s)) if candidate["status"] == "withheld"
            ),
        })
    st.dataframe(rows, hide_index=True, alt="Matched finish ranks and time differences for the selected pair in every joint setting.")
    show_setting_contrasts(rows)



def show_circuit():
    # Independently drawn, fictional outline for the header. No geometry enters the simulation.
    outline = [[1, 1], [2, 2.1], [5, 2.5], [7, 1.5], [9, 2.7],
               [10, 2.0], [8.7, 0.5], [6.0, 0.3], [5, 1.0], [3.1, 0.5], [1, 1]]
    st.echarts_chart(
        {
            "grid": {"top": 8, "bottom": 8, "left": 8, "right": 8},
            "xAxis": {"type": "value", "min": 0, "max": 11, "show": False},
            "yAxis": {"type": "value", "min": 0, "max": 3.3, "show": False},
            "tooltip": {"show": False},
            "series": [
                {"type": "line", "data": outline, "smooth": 0.3, "symbol": "none", "silent": True,
                 "lineStyle": {"width": 8, "color": "#282B30"}},
                {"type": "line", "data": outline, "smooth": 0.3, "symbol": "none", "silent": True,
                 "lineStyle": {"width": 3, "color": "#F8F1E4"}},
                {"type": "scatter", "data": [outline[0]], "symbol": "rect", "symbolSize": 8,
                 "itemStyle": {"color": PIT_COLOR}, "silent": True},
            ],
        },
        key="juniper_circuit_outline", height=85,
        alt="Fictional Juniper Circuit outline. Illustration only, not used for race calculations.",
    )


def main():
    st.set_page_config(page_title="Pit or Push", layout="wide", page_icon="🏁")
    with st.container(horizontal=True, horizontal_alignment="center"):
        with st.container(width=1360, gap="small"):
            header, mascot, circuit = st.columns([3.5, 1.5, 1], vertical_alignment="center")
            with header:
                st.title(":primary[Pit] or Push")
                st.caption("Synthetic motorsport strategy decision support · Juniper Circuit")
            with mascot:
                # Streamlit may run a newer checkout than its installed package.
                car_path = Path(__file__).resolve().parent / "assets" / "race-car.png"
                try:
                    car_image = car_path.read_bytes()
                except OSError:
                    car_image = None
                if car_image is not None:
                    st.image(
                        car_image,
                        width=230,
                        alt="Original fictional red-and-black race car with a checkered rear-wing accent.",
                    )
            with circuit:
                show_circuit()
            st.info("All drivers, crossings, tyre assumptions and outcomes are fictional. "
                    "The conditional shares are scenario weights, with no empirical calibration.")
            views = {"Five-lap strategy": show_five_lap_strategy, "Full-race strategy": show_full_race_strategy}
            view = st.segmented_control("Workspace", list(views), default="Five-lap strategy", required=True, key="workspace")
            views[view]()


if __name__ == "__main__":
    main()
