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
    select_cell(app, 3.75, 2.0)
    assert not app.exception
    assert [item.value for item in app.slider] == [3.75, 2.0]
    assert [item.value for item in app.metric][:2] == ["P3", "P1"]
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
    assert [item.value for item in app.metric] == ["P3", "P1", "-4.500 s"]
    replay = next(chart.spec for chart in app.echarts_chart if chart.key.startswith("replay_"))
    assert replay["timeline"]["data"] == ["Restart", "Lap 1", "Lap 2", "Lap 3", "Lap 4", "Lap 5"]
    assert replay["timeline"]["autoPlay"] is False
    assert all(series["symbol"].startswith("path://") for series in replay["series"])
    assert [series["itemStyle"]["color"] for series in replay["series"]] == ["#C12837", "#30343B"]
    assert replay["options"][-1]["series"][0]["data"] == [["P1", "Pit now"]]
    assert replay["options"][-1]["series"][1]["data"] == [["P3", "Stay out"]]
    app.button(key="preset_Expensive stop").click().run()
    assert [item.value for item in app.slider] == [10.0, 1.25]
    assert [item.value for item in app.metric] == ["P3", "P5", "+5.300 s"]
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
    assert len(app.dataframe[0].value) == 8
    assert app.dataframe[1].value["Weight"].tolist() == ["12.5%"] * 8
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
