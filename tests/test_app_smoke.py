
from pathlib import Path

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_dashboard_loads_without_exceptions():
    app = AppTest.from_file(str(APP_PATH)).run()

    assert len(app.exception) == 0
    assert any(
        item.value == "Project Overview"
        for item in app.subheader
    )


def test_all_navigation_pages_load_without_exceptions():
    pages = [
        "Dashboard",
        "Prescription Reader",
        "Medicine References",
        "Medicine Catalogue",
        "PMBI Catalogue",
        "AI Assistant",
        "About",
    ]

    app = AppTest.from_file(str(APP_PATH)).run()

    for page in pages:
        app.radio[0].set_value(page).run()

        assert len(app.exception) == 0, (
            f"Application failed on page: {page}"
        )
