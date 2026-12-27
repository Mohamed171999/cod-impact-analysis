"""Every page of the Streamlit app must open without an error."""
import pytest
from streamlit.testing.v1 import AppTest

from cod_impact.config import ROOT


@pytest.mark.parametrize("page", ["Decision", "Demand & substitution", "Order quality", "Orders to call"])
def test_page_opens(page):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    app.sidebar.radio[0].set_value(page).run()
    assert not app.exception
    assert app.title[1].value  # the first title is in the sidebar
