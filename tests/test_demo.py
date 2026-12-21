import re
from pathlib import Path

from streamlit.testing.v1 import AppTest


DEMO = Path(__file__).resolve().parents[1] / "src" / "pit_or_push" / "demo.py"


def test_optional_car_image_resolves_from_app_directory(tmp_path):
    script = tmp_path / "demo.py"
    script.write_bytes(DEMO.read_bytes())
    app = AppTest.from_file(str(script)).run(timeout=20)
    assert not app.exception
    assert not app.get("image")
    assert [item.value for item in app.metric] == ["P3", "P3", "-1.700 s"]

    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "race-car.png").write_bytes((DEMO.parent / "assets" / "race-car.png").read_bytes())
    app.run(timeout=20)
    assert not app.exception
    assert len(app.get("image")) == 1
    assert [item.value for item in app.metric] == ["P3", "P3", "-1.700 s"]


def select_cell(app, loss, gain):
    chart = next(chart for chart in app.echarts_chart if chart.key.startswith("decision_boundary_"))
    data = chart.datasets[chart.spec["dataset"]["source"]["name"]]
    indices = data.index[(data["loss"] == f"{loss:.2f}") & (data["gain"] == f"{gain:.2f}")]
    assert len(indices) == 1
    app.session_state[chart.key] = {
        "selection": {"selected": [{"series_index": 0, "data_indices": [int(indices[0])]}], "areas": []},
    }
    app.run()


def test_five_lap_interactions_and_withholding():
    app = AppTest.from_file(str(DEMO)).run(timeout=20)
    assert not app.exception
    assert [item.value for item in app.metric] == ["P3", "P3", "-1.700 s"]
    spec = next(chart.spec for chart in app.echarts_chart if chart.key.startswith("decision_boundary_"))
    assert spec["tooltip"]["confine"] is True
    assert "<br>" not in spec["tooltip"]["formatter"]
    assert spec["dataZoom"][0]["filterMode"] == "none"
    assert spec["backgroundColor"] == "#171B22"
    assert [piece["color"] for piece in spec["visualMap"]["pieces"]] == ["#437BA6", "#D9E4EB", "#D5A13C", "#777D87"]
    assert spec["xAxis"]["axisLabel"]["textBorderWidth"] == spec["yAxis"]["axisLabel"]["textBorderWidth"] == 0
    swatches = re.findall(r'background-color:(#[0-9A-F]{6});[^"]*"></span>([^<]+)</span>', app.html[0].value)
    cell_colors = {piece["label"]: piece["color"] for piece in spec["visualMap"]["pieces"]}
    assert swatches == [
        (cell_colors["Pit finishes ahead"], "Pit ahead"),
        (cell_colors["Stay finishes ahead"], "Stay ahead"),
        (cell_colors["Equal scenario rank"], "Equal rank"),
        (cell_colors["Withheld"], "Withheld"),
    ]
    elements = list(app)
    assert elements.index(app.metric[0]) < elements.index(app.slider[0])
    select_cell(app, 3.75, 2.0)
    assert not app.exception
    assert [item.value for item in app.slider] == [3.75, 2.0]
    assert [(item.label, item.value) for item in app.metric][:2] == [
        (":blue[●] Pit now", "P1"), (":orange[●] Stay out", "P3"),
    ]
    select_cell(app, 1.75, 1.25)
    assert not app.exception and not app.metric
    assert "Comparison withheld" in app.warning[0].value
    app.slider(key="five_lap_pit_loss").set_value(3.75).run()
    assert [item.value for item in app.metric] == ["P3", "P3", "-1.700 s"]
    app.checkbox(key="five_lap_feasible").uncheck().run()
    assert not app.exception and not app.metric


def test_presets_replay_and_withholding_share_the_same_results():
    app = AppTest.from_file(str(DEMO)).run(timeout=20)
    app.button(key="preset_Cheap stop").click().run()
    assert not app.exception
    assert [item.value for item in app.slider] == [1.0, 1.25]
    assert [item.value for item in app.metric] == ["P1", "P3", "-4.500 s"]
    replay = next(chart.spec for chart in app.echarts_chart if chart.key.startswith("replay_"))
    assert replay["xAxis"]["axisLabel"]["textBorderWidth"] == replay["yAxis"]["axisLabel"]["textBorderWidth"] == 0
    assert replay["timeline"]["data"] == ["Restart", "Lap 1", "Lap 2", "Lap 3", "Lap 4", "Lap 5"]
    assert replay["timeline"]["autoPlay"] is False
    assert all(series["symbol"].startswith("path://") for series in replay["series"])
    assert [series["itemStyle"]["color"] for series in replay["series"]] == ["#437BA6", "#D5A13C"]
    assert replay["options"][-1]["series"][0]["data"] == [{"name": "P1", "value": ["P1", "Pit now"]}]
    assert replay["options"][-1]["series"][1]["data"] == [{"name": "P3", "value": ["P3", "Stay out"]}]
    app.button(key="preset_Expensive stop").click().run()
    assert [item.value for item in app.slider] == [10.0, 1.25]
    assert [item.value for item in app.metric] == ["P5", "P3", "+5.300 s"]
    # A cell selection and another preset must both update, even after visiting the same settings.
    select_cell(app, 1.75, 1.25)
    assert not app.metric
    assert not any(chart.key.startswith("replay_") for chart in app.echarts_chart)
    app.button(key="preset_Borderline").click().run()
    assert [item.value for item in app.metric] == ["P3", "P3", "-1.700 s"]
    app.checkbox(key="five_lap_feasible").uncheck().run()
    assert all(button.disabled for button in app.button)
    assert not any(chart.key.startswith("replay_") for chart in app.echarts_chart)


def test_complete_strategy_switch_and_disable():
    app = AppTest.from_file(str(DEMO)).run(timeout=20)
    app.segmented_control(key="workspace").set_value("Full-race strategy").run()
    assert not app.exception
    assert [item.value for item in app.metric] == ["3.2", "6.0", "-2.8"]
    assert len(next(frame.value for frame in app.dataframe if "Driver" in frame.value)) == 6
    assert len(next(frame.value for frame in app.dataframe if "Plan" in frame.value)) == 8
    paired = next(frame.value for frame in app.dataframe if "Weight" in frame.value)
    assert paired["Weight"].tolist() == ["12.5%"] * 8
    assert paired["Pit rank"].tolist() == [1, 2, 1, 4, 3, 6, 3, 6]
    assert paired["Stay rank"].tolist() == [6] * 8
    rank_chart = next(chart.spec for chart in app.echarts_chart if chart.key == "full_race_rank_chart")
    assert rank_chart["xAxis"]["axisLabel"]["textBorderWidth"] == rank_chart["yAxis"]["axisLabel"]["textBorderWidth"] == 0
    assert [series["itemStyle"]["color"] for series in rank_chart["series"]] == ["#437BA6", "#D5A13C"]
    timeline = next(chart.spec for chart in app.echarts_chart if chart.key.startswith("tyre_timeline_"))
    assert timeline["series"][0]["data"][0]["name"] == "Hard"
    assert timeline["series"][0]["data"][0]["value"] == 6
    assert timeline["series"][0]["data"][1]["name"] == "Soft"
    assert timeline["series"][0]["data"][1]["value"] == 16
    assert timeline["series"][1]["data"][0]["name"] == "Medium"
    assert timeline["series"][1]["data"][0]["value"] == 10
    app.segmented_control(key="full_race_pit_plan").set_value("pit-medium").run()
    assert not app.exception
    assert [item.value for item in app.metric] == ["3.5", "6.0", "-2.5"]
    timeline = next(chart.spec for chart in app.echarts_chart if chart.key.startswith("tyre_timeline_"))
    assert timeline["series"][0]["data"][1]["name"] == "Medium"
    app.toggle(key="full_race_feasible").set_value(False).run()
    assert not app.exception and not app.metric and not app.dataframe
    assert not any(chart.key.startswith("tyre_timeline_") for chart in app.echarts_chart)
