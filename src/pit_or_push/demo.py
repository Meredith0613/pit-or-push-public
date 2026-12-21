"""Interactive synthetic motorsport strategy scenarios."""

from dataclasses import replace
from pathlib import Path
from textwrap import fill

import pandas as pd
import streamlit as st

from pit_or_push.decision_boundary import LABEL, PACE_GAINS_MS, PIT_LOSSES_MS, lap_five_result, sweep
from pit_or_push.finish_distribution import conditional_finish_distribution
from pit_or_push.full_race import FINISH_LAPS, STAY_STOP_LAP
from pit_or_push.green_laps import DEFAULT_GAIN_MS, DRIVERS, PIT_LOSS_MS, SUBJECT, synthetic_five_laps, compare_branches


CARBON = "#171B22"
IVORY = "#F8F3E9"
RED = "#AD1739"
PIT_COLOR = "#437BA6"
STAY_COLOR = "#D5A13C"
GUNMETAL = "#777D87"
ICE = "#D9E4EB"
# Presentation only. Keep the same outcome categories even if Cloud has an older installed package.
OUTCOME_COLORS = {
    "Pit finishes ahead": PIT_COLOR,
    "Equal scenario rank": ICE,
    "Stay finishes ahead": STAY_COLOR,
    "Withheld": GUNMETAL,
}
DARK_CHART = {
    "backgroundColor": CARBON,
    "textStyle": {"color": IVORY},
    "animationDuration": 250,
    "animationDurationUpdate": 250,
}
DARK_AXIS = {
    # Streamlit's theme otherwise adds a light 2px outline around tick text.
    "axisLabel": {"color": ICE, "hideOverlap": True, "textBorderWidth": 0},
    "nameTextStyle": {"color": ICE},
    "axisLine": {"lineStyle": {"color": GUNMETAL}},
    "axisTick": {"lineStyle": {"color": GUNMETAL}},
    "splitLine": {"lineStyle": {"color": "#404650"}},
}
PRESETS = {
    "Cheap stop": (1.0, 1.25),
    "Borderline": (3.75, 1.25),
    "Expensive stop": (10.0, 1.25),
}
TYRE_COLORS = {"hard": ICE, "medium": STAY_COLOR, "soft": RED}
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
    st.subheader("Scenario controls")
    feasible = st.checkbox(
        "Assume a permitted, executable pit stop", value=True, key="five_lap_feasible", persist_state="session",
    )
    with st.container(horizontal=True, gap="xsmall"):
        current = (st.session_state["five_lap_pit_loss"], st.session_state["five_lap_gain"])
        for label, (loss, gain) in PRESETS.items():
            st.button(label, key=f"preset_{label}", on_click=apply_preset, args=(loss, gain),
                      type="primary" if feasible and current == (loss, gain) else "secondary",
                      disabled=not feasible, wrap=True, help=f"{loss:g} s loss · {gain:g} s/lap gain")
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
    st.caption(
        f"Warm-up +{pit_tyres.first_lap_warmup_ms / 1000:g} s on first pit-branch green lap · "
        f"{assumptions['neutralized_transit_to_restart_s']:g} s Safety Car transit · "
        f"Fixed rivals, one pass per lap after catching with {assumptions['minimum_gap_s']:g} s clearance."
    )
    with st.expander("Field, tyres and continuation"):
        st.markdown(
            f"**Stay** · {stay_tyres.age_laps}-lap-old {stay_tyres.compound}s at restart  \n"
            f"**Pit** · {pit_tyres.age_laps}-lap-old {pit_tyres.compound}s at restart"
        )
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
    codes = {outcome: index for index, outcome in enumerate(OUTCOME_COLORS)}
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
        "itemStyle": {"borderColor": CARBON, "borderWidth": 0.4},
        "emphasis": {"itemStyle": {"borderColor": IVORY, "borderWidth": 2}},
    }
    series = [heatmap]
    if selection is not None and draw_marker:
        pit_loss, gain = selection
        series.append({
            "type": "scatter", "data": [[f"{pit_loss:.2f}", f"{gain:.2f}"]],
            "silent": True, "tooltip": {"show": False}, "symbolSize": 16, "z": 10,
            "itemStyle": {"color": IVORY, "borderColor": CARBON, "borderWidth": 3, "opacity": 1},
        })
    st.echarts_chart(
        {
            **DARK_CHART,
            "dataset": {"source": data},
            "grid": {"left": 54, "right": 16, "top": 16, "bottom": 76},
            "xAxis": {**DARK_AXIS, "type": "category", "name": "Net pit loss (s)", "nameLocation": "middle", "nameGap": 27,
                      "data": list(dict.fromkeys(data["loss"])), "axisLabel": {**DARK_AXIS["axisLabel"], "interval": 7}},
            "yAxis": {**DARK_AXIS, "type": "category", "name": "Gain (s/lap)", "nameLocation": "middle", "nameGap": 35,
                      "data": list(dict.fromkeys(data["gain"])), "axisLabel": {**DARK_AXIS["axisLabel"], "interval": 1}},
            "tooltip": {
                "trigger": "item", "renderMode": "richText", "confine": True,
                "formatter": "Pit loss {@loss} s\nFresh gain {@gain} s/lap\n{@detail}",
            },
            "visualMap": {
                "type": "piecewise", "dimension": 2, "seriesIndex": 0, "show": False,
                "selectedMode": False,
                "pieces": [
                    {"value": codes[name], "label": name, "color": color}
                    for name, color in OUTCOME_COLORS.items()
                ],
            },
            # A narrower view makes small cells touchable without changing their dataset indices.
            "dataZoom": [{"type": "slider", "xAxisIndex": [0], "filterMode": "none", "height": 18,
                          "bottom": 10, "showDataShadow": False, "borderColor": GUNMETAL,
                          "backgroundColor": "#303640", "fillerColor": "rgba(67,123,166,0.4)",
                          "handleStyle": {"color": ICE}, "textStyle": {"color": ICE}}],
            "series": series,
        },
        height=330, key=boundary_key(selection), on_select="rerun" if selection is not None else "ignore",
        alt="Select a pit-loss and fresh-tyre-gain cell for the fifth-green-lap group comparison. Sliders provide the same selection.",
    )


def show_boundary_legend():
    labels = (
        ("Pit finishes ahead", "Pit ahead"), ("Stay finishes ahead", "Stay ahead"),
        ("Equal scenario rank", "Equal rank"), ("Withheld", "Withheld"),
    )
    # Explicit color tiles use the same hex values as the chart and wrap on narrow screens.
    items = "".join(
        f'<span style="display:inline-flex;align-items:center;gap:0.3rem;white-space:nowrap">'
        f'<span aria-hidden="true" style="width:0.8rem;height:0.8rem;display:inline-block;'
        f'background-color:{OUTCOME_COLORS[outcome]};border:1px solid {CARBON};border-radius:2px"></span>'
        f'{label}</span>'
        for outcome, label in labels
    )
    st.html(f'<div aria-label="Decision boundary legend" style="display:flex;flex-wrap:wrap;gap:0.3rem 0.8rem;'
            f'font-size:0.85rem;align-items:center">{items}</div>')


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
            {"data": [{"name": f"P{pair[action]['laps'][index]['subject_group_rank']}",
                       "value": [f"P{pair[action]['laps'][index]['subject_group_rank']}", label]}]}
            for action, label in (("pit", "Pit now"), ("stay", "Stay out"))
        ]}
        for index in range(len(laps))
    ]
    st.subheader("Lap-by-lap replay")
    st.caption("Play or step from restart to lap five. Each marker shows Cedar's group position at a modeled scoring line.")
    st.echarts_chart(
        {
            **DARK_CHART,
            "timeline": {
                "axisType": "category", "autoPlay": False, "loop": False, "playInterval": 900,
                "bottom": 6, "left": 12, "right": 12,
                "label": {"color": ICE, "fontSize": 11},
                "lineStyle": {"color": GUNMETAL}, "itemStyle": {"color": ICE},
                "checkpointStyle": {"color": RED, "borderColor": IVORY},
                "controlStyle": {"color": ICE, "borderColor": ICE},
                "data": ["Restart" if index == 0 else f"Lap {index}" for index in range(len(laps))],
            },
            "grid": {"top": 16, "left": 72, "right": 20, "bottom": 76},
            "xAxis": {**DARK_AXIS, "type": "category", "data": [f"P{rank}" for rank in range(1, len(DRIVERS) + 1)]},
            "yAxis": {**DARK_AXIS, "type": "category", "data": ["Stay out", "Pit now"],
                      "splitLine": {"show": True, "lineStyle": {"color": "#404650", "type": "dashed"}}},
            "tooltip": {"trigger": "item", "confine": True, "renderMode": "richText", "formatter": "{a}: {b}"},
            "series": [
                {"type": "scatter", "name": label, "symbol": CAR_MARKER, "symbolSize": [32, 16],
                 "itemStyle": {"color": color, "borderColor": IVORY, "borderWidth": 0.6},
                 "label": {"show": True, "position": "top", "formatter": "{b}", "color": IVORY, "fontWeight": "bold"},
                 "data": []}
                for label, color in (("Pit now", PIT_COLOR), ("Stay out", STAY_COLOR))
            ],
            "options": frames,
        },
        height=240, key=f"replay_{boundary_key(selection)}",
        alt="Play or step through Cedar's simulated pit and stay positions from restart through lap five. The rank table below contains the same values.",
    )


def show_pair(pair, rows, current, stay_tyres, pit_tyres):
    stay, pit = pair["stay"], pair["pit"]
    stay_rank, stay_time = lap_five_result(stay)
    pit_rank, pit_time = lap_five_result(pit)
    rank_delta = pit_rank - stay_rank
    elapsed_delta = pit_time - stay_time
    outcome = ("Pit finishes ahead in group rank" if rank_delta < 0 else
               "Stay finishes ahead in group rank" if rank_delta > 0 else "Equal group rank")
    st.markdown(f"**{outcome} after five green laps**")
    with st.grid(3, min_column_width=160, gap="small"):
        for action, branch, rank, tyres in (
            (":blue[●] Pit now", pit, pit_rank, pit_tyres),
            (":orange[●] Stay out", stay, stay_rank, stay_tyres),
        ):
            with st.container(border=True, height="stretch", gap="xsmall"):
                st.metric(action, f"P{rank}")
                st.caption(f"P{branch['laps'][0]['subject_group_rank']} at restart · {tyres.age_laps}-lap-old {tyres.compound}s")
        with st.container(border=True, height="stretch", gap="xsmall"):
            st.metric("Pit − stay elapsed time", f"{elapsed_delta:+.3f} s")
            if elapsed_delta < 0:
                timing = f"Pit crosses {abs(elapsed_delta):.3f} s sooner"
            elif elapsed_delta > 0:
                timing = f"Pit crosses {elapsed_delta:.3f} s later"
            else:
                timing = "Same crossing time"
            st.caption(f"{timing} at lap five · negative favors pit on time")
    show_boundary_explanation(rows, current, pair)


def show_lap_details(pair):
    stay, pit = pair["stay"], pair["pit"]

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
    st.caption(LABEL)
    rows, assumptions, stay_tyres, pit_tyres = demo_inputs()
    apply_boundary_selection(rows)
    # Reserve the result area above the widgets. Calculate it only after reading the current controls.
    results = st.container(gap="xsmall")
    controls, chart = st.columns([1, 2.1], gap="medium")
    with controls:
        with st.container(border=True, gap="xsmall"):
            feasible, pit_loss, gain = show_assumptions(assumptions, stay_tyres, pit_tyres)
    selected = next((row for row in rows if row["pit_loss_s"] == pit_loss and row["fresh_tyre_gain_s_per_lap"] == gain), None)
    with chart:
        st.subheader("Decision boundary")
        st.caption("Select a cell or use the sliders. Drag the zoom range to enlarge narrow cells; the circle marks the current setting.")
        show_boundary_legend()
        show_boundary(rows, (pit_loss, gain) if feasible else None, draw_marker=selected is not None)
    with results:
        if not feasible:
            st.info("Enable the pit feasibility assumption to compare the selected branches.")
            return
        if selected is None:
            st.warning("Comparison withheld. Select an assumption pair on the declared scenario grid.")
            return
        try:
            pair = compare_branches(round(pit_loss * 1000), stay_tyres,
                                    replace(pit_tyres, pace_gain_ms=round(gain * 1000)))
        except ValueError as exc:
            st.warning(f"Comparison withheld. {exc}.")
            return
        else:
            show_pair(pair, rows, selected, stay_tyres, pit_tyres)
    show_lap_replay(pair, (pit_loss, gain))
    show_lap_details(pair)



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
    st.subheader("Finish-rank shares")
    st.caption("Scenario weights for the selected plans and six-car group. No empirical calibration.")
    data = pd.DataFrame({
        "Group rank": [f"P{rank}" for rank in pit_driver["rank_probabilities"]],
        "Pit now": list(pit_driver["rank_probabilities"].values()),
        "Stay out": list(stay_driver["rank_probabilities"].values()),
    })
    st.echarts_chart(
        {
            **DARK_CHART,
            "dataset": {"source": data},
            "grid": {"left": 52, "right": 18, "top": 18, "bottom": 52},
            "legend": {"bottom": 8, "textStyle": {"color": ICE}},
            "tooltip": {"trigger": "axis", "valueFormatter": "percent", "confine": True, "renderMode": "richText"},
            "xAxis": {**DARK_AXIS, "type": "category"},
            "yAxis": {**DARK_AXIS, "type": "value", "min": 0, "max": 1,
                      "axisLabel": {**DARK_AXIS["axisLabel"], "formatter": "percent"}},
            "series": [
                {"type": "bar", "name": name, "encode": {"x": "Group rank", "y": name},
                 "itemStyle": {"color": color}, "barMaxWidth": 54}
                for name, color in (("Pit now", PIT_COLOR), ("Stay out", STAY_COLOR))
            ],
        },
        height=270,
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
                          "color": IVORY if compound == "soft" else CARBON,
                          "fontWeight": "bold", "fontSize": 11},
            })
        series.append({"name": f"Stint {index + 1}", "type": "bar", "stack": "tyres",
                       "barMaxWidth": 32, "data": data})
    st.echarts_chart(
        {
            "grid": {"top": 10, "left": 72, "right": 18, "bottom": 48},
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
        st.metric(f"{label} expected group rank", f"{driver['expected_group_rank']:.1f}")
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
    st.markdown(f"**{FINISH_LAPS} green laps to finish · {weights['declared_scenarios']} settings, "
                f"{weights['weight_per_scenario']:.1%} weight each**")
    plans = {plan["id"]: plan for plan in report["plans"]}
    comparison = report["strategy_comparison"]
    st.subheader("Selected strategy plans")
    pit_col, stay_col = st.columns(2)
    with pit_col:
        with st.container(border=True, gap="xsmall"):
            pit_id = st.segmented_control(
                ":blue[●] Pit at restart", [key for key, plan in plans.items() if plan["initial_action"] == "pit"],
                default="pit-soft", required=True, key="full_race_pit_plan",
                format_func=lambda key: plan_tyres(plans[key]), wrap=True, persist_state="session",
            )
            st.caption(plan_schedule(plans[pit_id]))
            pit_results = st.container(gap="xsmall")
    with stay_col:
        with st.container(border=True, gap="xsmall"):
            stay_id = st.segmented_control(
                f":orange[●] Stay to lap {STAY_STOP_LAP}", [key for key, plan in plans.items() if plan["initial_action"] == "stay"],
                default="stay-medium", required=True, key="full_race_stay_plan",
                format_func=lambda key: plan_tyres(plans[key]), wrap=True, persist_state="session",
            )
            st.caption(plan_schedule(plans[stay_id]))
            stay_results = st.container(gap="xsmall")
    pit, stay = plans[pit_id], plans[stay_id]
    complete = pit["unsupported_probability_mass"] == stay["unsupported_probability_mass"] == 0
    with pit_results:
        show_selected_plan(pit, "Pit", complete)
    with stay_results:
        show_selected_plan(stay, "Stay", complete)
    if complete:
        rank_difference = pit["drivers"][SUBJECT]["expected_group_rank"] - stay["drivers"][SUBJECT]["expected_group_rank"]
        with st.container(border=True, gap="xsmall"):
            st.metric("Selected plans · pit − stay expected rank", f"{rank_difference:+.1f}")
            st.caption("Lower expected group rank is better. A negative difference favors pit on this metric.")
    else:
        st.warning("Selected rank distributions withheld because a setting is unsupported. Mean-rank and winner-share bounds appear below.")

    if comparison["status"] == "compared":
        best = comparison["best_complete_by_action"]
        st.markdown("**Best fixed plans across the tested grid**")
        st.caption(" ".join(
            f"{action.capitalize()}: {best[action]['expected_group_rank']:.1f} — "
            f"{', '.join(plan_schedule(plans[plan_id]) for plan_id in best[action]['plan_ids'])}."
            for action in ("pit", "stay")
        ))
    else:
        st.warning(f"Overall plan comparison withheld. {comparison['reason']}.")
    warmup = report["assumptions"]["subject_tyre_sets"]["medium-new"]["first_lap_warmup_ms"] / 1000
    st.caption(f"Assumptions: uninterrupted dry green laps · restart loss {losses} s · "
               f"soft degradation {rates} ms per tyre lap · {warmup:g} s first-lap warm-up · "
               "fixed rival free pace and no further rival stops · catch before passing. "
               "All shares are equally weighted scenario shares.")

    show_tyre_timeline(pit, stay, report["assumptions"]["starting_set"])
    if complete:
        show_rank_distributions(pit, stay)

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

    with st.expander("Conditional winner shares and all eight fixed plans"):
        show_plan_evidence(report, pit, stay)
    with st.expander("Paired setting results and sensitivity explanation"):
        show_paired_settings(report, pit_id, stay_id)


def show_plan_evidence(report, pit, stay):

    st.subheader("Conditional winner shares")
    st.caption("Shares refer to the named group under each fixed plan. They have no empirical calibration.")
    if pit["most_likely_winners"] is not None and stay["most_likely_winners"] is not None:
        pit_winners = ", ".join(report["drivers"][car] for car in pit["most_likely_winners"])
        stay_winners = ", ".join(report["drivers"][car] for car in stay["most_likely_winners"])
        st.markdown(f"**Highest group winner share** · Pit {pit_winners} · Stay {stay_winners}")
    st.dataframe([
        {
            "Driver": name,
            "Pit mean rank": bounded_value(pit["drivers"][car], "expected_group_rank", ".1f"),
            "Stay mean rank": bounded_value(stay["drivers"][car], "expected_group_rank", ".1f"),
            "Pit P1 share": bounded_value(pit["drivers"][car], "win_probability", ".0%"),
            "Stay P1 share": bounded_value(stay["drivers"][car], "win_probability", ".0%"),
        }
        for car, name in report["drivers"].items()
    ], hide_index=True, key="winner_shares", alt="Expected group ranks and conditional first-place shares for each named driver under both selected plans.")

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
    ], hide_index=True, key="complete_plans", alt="Eight fixed plans with expected Cedar rank, downside and scenario coverage.")


def show_paired_settings(report, pit_id, stay_id):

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
    st.dataframe(rows, hide_index=True, key="paired_settings", alt="Matched finish ranks and time differences for the selected pair in every joint setting.")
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
                 "lineStyle": {"width": 8, "color": CARBON}},
                {"type": "line", "data": outline, "smooth": 0.3, "symbol": "none", "silent": True,
                 "lineStyle": {"width": 3, "color": IVORY}},
                {"type": "scatter", "data": [outline[0]], "symbol": "rect", "symbolSize": 8,
                 "itemStyle": {"color": RED}, "silent": True},
            ],
        },
        key="juniper_circuit_outline", width=162, height=78,
        alt="Fictional Juniper Circuit outline. Illustration only, not used for race calculations.",
    )


def show_hero():
    with st.container(border=True, gap="xsmall"):
        intro, artwork = st.columns([2.3, 1], vertical_alignment="center", gap="small")
        with intro:
            with st.container(gap="xsmall"):
                st.title(":primary[Pit or Push]", width="content")
                st.markdown("**Stop for fresh tyres or preserve track position at a Safety Car restart?**")
        with artwork:
            with st.container(horizontal_alignment="center", gap="xsmall"):
                # Streamlit may run a newer checkout than its installed package.
                car_path = Path(__file__).resolve().parent / "assets" / "race-car.png"
                try:
                    car_image = car_path.read_bytes()
                except OSError:
                    car_image = None
                with st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center", gap="xsmall"):
                    if car_image is not None:
                        st.image(car_image, width=112,
                                 alt="Original fictional red-and-black race car with a checkered rear-wing accent.")
                    show_circuit()
                st.caption("Juniper Circuit · Cedar · Six fictional cars")
        st.markdown("**Synthetic simulation.** All drivers, crossings, tyre assumptions and outcomes are fictional. "
                    "The conditional shares are scenario weights, with no empirical calibration.")


def main():
    st.set_page_config(page_title="Pit or Push", layout="wide", page_icon="🏁")
    with st.container(horizontal=True, horizontal_alignment="center"):
        with st.container(width=1360, gap="small"):
            show_hero()
            views = {"Five-lap strategy": show_five_lap_strategy, "Full-race strategy": show_full_race_strategy}
            view = st.segmented_control("Workspace", list(views), default="Five-lap strategy", required=True,
                                        key="workspace", wrap=True)
            views[view]()


if __name__ == "__main__":
    main()
