from streamlit.testing.v1 import AppTest


def test_demo_runs_and_threshold_controls():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    assert not app.exception
    assert len(app.tabs) == 6
    assert len(app.get("plotly_chart")) == 4
    assert app.tabs[2].label == "Signal test"
    assert app.tabs[3].label == "BTC case"
    assert any("No demonstrated trading benefit" in x.value for x in app.markdown)
    assert any("Synthetic run" in x.value for x in app.info)
    assert any("Inconclusive" in x.value for x in app.warning)
    net = next(x.value for x in app.markdown if "Net return difference" in x.value)
    assert any("SYNTHETIC DEMO" in el.proto.body for el in app.get("html"))
    assert any("LAST SESSION" in el.proto.body for el in app.get("html"))
    app.number_input[0].set_value(100).run()
    assert not app.exception
    assert any("minimum-post threshold" in x.value for x in app.warning)
    # Exploration sliders must never affect the frozen comparison.
    assert net in [x.value for x in app.markdown]


def test_upload_mode_prompts_for_both_files():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    app.radio[0].set_value("Upload CSVs").run()
    assert not app.exception
    assert len(app.get("file_uploader")) == 2
    assert not app.get("plotly_chart")
