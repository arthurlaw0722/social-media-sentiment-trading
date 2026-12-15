from streamlit.testing.v1 import AppTest


def test_demo_runs_and_threshold_controls():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    assert not app.exception
    assert len(app.tabs) == 4
    assert len(app.get("plotly_chart")) == 3
    assert any("SYNTHETIC DEMO" in el.proto.body for el in app.get("html"))
    assert any("LAST SESSION" in el.proto.body for el in app.get("html"))
    app.number_input[0].set_value(100).run()
    assert not app.exception
    assert any("minimum-post threshold" in x.value for x in app.warning)


def test_upload_mode_prompts_for_both_files():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    app.radio[0].set_value("Upload CSVs").run()
    assert not app.exception
    assert len(app.get("file_uploader")) == 2
    assert not app.get("plotly_chart")
