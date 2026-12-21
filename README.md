# Pit or Push

An interactive decision-support showcase for a fictional motorsport scenario. Should a driver stop for fresher tyres during a neutralization, or preserve track position and stop later?

[**Open the Streamlit demo**](https://pit-or-push-public.streamlit.app/) · [Source code](https://github.com/Meredith0613/pit-or-push-public)

**Try the decision:** at a 3.75 s pit loss, increase the assumed fresh-tyre gain from 1.25 to 2 s/lap. Cedar's pit branch moves from P3 to P1 while the stay branch remains P3.

| Interactive sensitivity | Outcome |
| --- | --- |
| 3.75 s loss, 1.25 s/lap gain | P3 / P3; pit crosses 1.700 s earlier |
| 3.75 s loss, 2 s/lap gain | Stay P3 / pit P1 |
| 1.75 s loss, 1.25 s/lap gain | Withheld due to tied restart crossings |

The dashboard explores 627 paired five-lap settings (510 supported, 117 withheld) and eight complete pit plans across eight equally weighted scenarios (64 projected plan runs). All inputs are independently constructed synthetic assumptions.

## Dashboard preview

Explore the fictional race-car and circuit illustrations, scenario presets, lap replay and tyre timelines. The captures below document the published cream-and-red interface at the pre-polish revision `a16c7db`. The local design refresh retains those functions, moves the selected strategy outcomes above the controls, and uses ivory editorial panels and dark analytical charts. Replacement captures are pending browser verification of the local version.

**Five-lap decision boundary.** Compare paired strategy outcomes as assumed pit loss and fresh-tyre pace change. Gray cells indicate withheld scenarios.

![Five-lap decision boundary with selectable cells, three presets, and scenario assumptions](assets/five-lap-decision-boundary.jpg)

**Paired outputs and lap replay.** Both branches finish P3 in the default setting, while the pit branch crosses 1.700 seconds earlier. Step through each modeled green lap to see how the ranks evolve.

![Default paired ranks and crossing-time difference, with playable lap-by-lap position replay](assets/five-lap-replay.jpg)

**Full-race strategy lab.** Compare fixed stop schedules under the same eight weighted settings. Mean ranks and downside describe the fictional six-car group.

![Full-race comparison showing early soft against staying to lap six for medium, with scenario rank and downside metrics](assets/full-race-comparison.jpg)

<details>
<summary>Tyre timelines, finish distributions, complete-plan comparison and paired sensitivities</summary>

![Side-by-side tyre schedules and weighted group-rank distributions over eight settings](assets/finish-rank-distribution.jpg)

![Conditional winner shares for the six fictional drivers and eight complete fixed plans](assets/complete-plan-comparison.jpg)

![Eight paired scenario results showing model sensitivity to restart loss and assumed tyre degradation](assets/paired-sensitivity.jpg)

</details>

Screenshots supplied by the project owner from the refreshed public synthetic demo on December 20, 2026. All displayed values are conditional simulated outcomes.

## Setup and demo

Use Python 3.12 or later. Python 3.13 is the local verification target. Create a fresh environment in this folder:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
python -m streamlit run src/pit_or_push/demo.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

Open the local URL printed by Streamlit. Dependency installation requires package-index access. The tests and application require no race data, API, account, or network data download.

For a Streamlit Community Cloud deployment, select this public repository, branch `main`, entry point `src/pit_or_push/demo.py`, and Python 3.13. The root `requirements.txt` installs the local package using the runtime pins in `pyproject.toml`. No secrets or external data files are required.

## Two interactive views

- **Five-lap strategy:** choose a cheap, borderline or expensive pit-stop preset, click a decision-boundary cell, or adjust the sliders. Narrow the chart's zoom range to enlarge cells. Play or step through the modeled lap-by-lap position replay. Compare ranks and crossing time after five green laps. Negative pit-minus-stay differences favor the pit branch on the corresponding metric. A tie in rank may still differ in elapsed time.
- **Full-race strategy:** compare two selected fixed pit schedules through the remaining 16 green laps with aligned tyre-stint timelines. Eight candidate plans are tested across eight equally weighted settings. Compare expected group rank, downside, finish-order shares, and coverage. Best fixed plans across the tested grid are identified separately from the selected pair. Expand the detailed evidence to inspect every plan and joint setting. Disable feasibility to withhold the comparison.

Both views reuse a deterministic, integer-millisecond crossing-time engine. A driver must catch a car and leave sufficient headway before passing; the model allows one pass involving the selected driver per lap and limited adjacent follower responses in the longer horizon. Unsupported traffic or infeasible schedules produce withheld results. Scenario weights retain unsupported mass and exact aggregate comparisons are withheld when coverage is incomplete.

## Synthetic provenance and assumptions

Juniper Circuit is fictional. Aster, Birch, Cedar, Dune, Ember and Flint are fictional drivers. All numerical scenario inputs were independently constructed for this showcase. The queue is generated by a cumulative sum of invented gaps; the inputs are independent of historical race records.

- Starting order A–F; the five adjacent crossing gaps in milliseconds are 1250, 2750, 1750, 3250 and 2250. A cumulative sum generates the six initial crossings. Cedar starts third, and the first crossing is the common time zero.
- Invented baseline lap time 87.5 s, neutralized transit 73 s, minimum headway 0.3 s, fresh-set first-lap warm-up 0.75 s. The short view sweeps 0–14 s pit loss and 0–2.5 s/lap pace gain in steps of 0.25. Its default is 3.75 s and 1.25 s/lap.
- The longer view assumes medium and soft free-pace gains of 0.6 and 1.1 s/lap, respectively. It uses a fictional two-dry-compound obligation, distinct replacement sets, stop opportunities at restart or lap 6, and an optional lap 11 stop. Green-stop loss is 13.5 s. Restart loss is either 3.75 or 13.5 s, crossed with soft degradation of 0, 35, 70 or 105 ms per completed tyre lap. Each of the eight settings has weight 12.5%. All rivals share identical exogenous pace and tyre obligations across branches.

These settings were specified as illustrative design inputs. Comparisons are conditional model outputs. No empirical calibration, real-world tyre benefit, live prediction, historical action validation or strategy optimality claim is made. Wet running, new neutralizations, penalties, interacting lapped cars, multi-car passing conflicts and detailed pit-lane interactions are outside the supported scenario.

## Verified synthetic example

The declared default loss and gain produce P3 in both five-lap branches, with the pit branch crossing 1.700 s sooner. Raising the gain to 2 s/lap at the same loss gives pit P1 and stay P3; a 1.75 s loss at 1.25 s/lap is withheld because the initial crossings tie. The eight complete plans each projected across all eight settings (64 simulations). The best fixed expected ranks in this fictional grid are 3.25 for pit and 5.25 for stay; these depend on the assumed inputs.

Verified on macOS with Python 3.13.7: fresh installation and dependency consistency checks succeeded, and the initial eight tests passed with private-project file access and network connections denied. The current ten tests cover the deterministic engine, interactive controls, replay data, tyre schedules, unsupported-state clearing and optional header artwork. Local runtime checks reproduced both strategy views and confirmed that an older installed package does not prevent the illustration from loading beside the running script.

The owner confirmed the hosted browser checks on December 20, 2026, including chart selection and hover, presets, lap playback, changing full-race plans and clearing outputs when feasibility is disabled. The pre-polish screenshots confirm the red title, smaller car and larger circuit in the requested order, readable tables and charts, and matching default results. Those captures show a blue/gold plot palette although the source at that revision specified red/charcoal. The cause of that palette difference was not verified. Full accessibility testing was outside these checks.

The subsequent local UI polish uses a shared presentation palette in the running app script (steel blue for pit, amber for stay, ice blue for equal rank, gunmetal for withheld). The script also loaded the intended palette and header illustration in a local check against the older installed package. The complete 627-row sweep and 64-run finish report matched the pre-change JSON hashes exactly. All ten regression tests passed, dependency consistency passed, and the localhost Streamlit agent API reproduced both defaults, three presets, unsupported/disabled states and the changed full-race plan. Chart selection payloads and replay data passed the headless tests. The desktop browser connection timed out, so actual rendered desktop and mobile layout, touch/zoom, chart click delivery and playback after the polish remain pending. The pre-polish screenshots are retained as the visual baseline.

The final local chart corrections explicitly remove Streamlit's inherited 2-pixel axis-label outline on the dark charts and render all four heatmap legend swatches directly from the cell-color mapping. The ten regression tests, both baseline hashes and local default runtime checks passed again. Rendered verification and replacement desktop/mobile screenshots remain pending because browser access timed out.

## Scope and attribution

This standalone public showcase is a minimized adaptation of the project's private historical study. It contains original algorithm implementations and independent synthetic fixtures. The private study, actual race inputs, source-derived observations, outcome templates, measured historical results and original Git history are excluded. Any future publication of historical aggregates or data requires a separate permissions review. The header race-car illustration is AI-generated for this fictional showcase and contains no real-team branding.

The interface uses [Streamlit](https://github.com/streamlit/streamlit/blob/develop/LICENSE) (Apache-2.0), its bundled charting library [Apache ECharts](https://github.com/apache/echarts/blob/master/LICENSE) (Apache-2.0), [pandas](https://github.com/pandas-dev/pandas/blob/main/LICENSE) (BSD-3-Clause), [pytest](https://github.com/pytest-dev/pytest/blob/main/LICENSE) (MIT, development) and [setuptools](https://github.com/pypa/setuptools/blob/main/LICENSE) (MIT, build). Packages are independently installed from their distributions. They retain their own license and notice terms; any future bundled deployment needs review of its actual distribution notices.

## License

Original code and independently authored showcase material are available under the [MIT License](LICENSE), copyright © 2026 Meredith Yu. Third-party software and materials retain their respective terms. Historical findings, source-derived race data, and private evidence are excluded from this package.
