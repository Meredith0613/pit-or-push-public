from pathlib import Path

from streamlit.testing.v1 import AppTest


DEMO = Path(__file__).resolve().parents[1] / "src" / "pit_or_push" / "demo.py"


def select_cell(app, loss, gain):
    chart = app.echarts_chart[0]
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
    spec = app.echarts_chart[0].spec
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


def test_complete_strategy_switch_and_disable():
    app = AppTest.from_file(str(DEMO)).run(timeout=20)
    app.segmented_control(key="workspace").set_value("Full-race strategy").run()
    assert not app.exception
    assert [item.value for item in app.metric] == ["3.2", "6.0", "-2.8"]
    assert len(app.dataframe[0].value) == 8
    assert app.dataframe[1].value["Weight"].tolist() == ["12.5%"] * 8
    app.segmented_control(key="full_race_pit_plan").set_value("pit-medium").run()
    assert not app.exception
    assert [item.value for item in app.metric] == ["3.5", "6.0", "-2.5"]
    app.toggle(key="full_race_feasible").set_value(False).run()
    assert not app.exception and not app.metric and not app.dataframe
