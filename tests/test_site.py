"""The public page must show the same numbers as the Python analysis."""
import json
import shutil
import subprocess
from dataclasses import asdict

import pytest

from cod_impact.analytics import load_orders, switching_rate
from cod_impact.build_site import DATA_JS, PREFIX, page_data
from cod_impact.config import ROOT, SAMPLE_CSV, Costs
from cod_impact.profit import monthly_value, profit_decision

CASES = [(Costs(), 1.0, 4500, 0.10), (Costs(gross_margin=0.20), 1.0, 1000, 0.25),
         (Costs(gross_margin=0.10), 1.0, 1000, 0.10), (Costs(return_shipping=90, cod_fee=40), 0.8, 300, 0.5),
         (Costs(gross_margin=0.70, outbound_shipping=5), 0.6, 9000, 0.0)]


def test_page_data_is_up_to_date():
    saved = json.loads(DATA_JS.read_text(encoding="utf-8").removeprefix(PREFIX).rstrip().rstrip(";"))
    assert saved == json.loads(json.dumps(page_data())), "Run: python -m cod_impact.build_site"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_browser_calculator_matches_python():
    df = load_orders(SAMPLE_CSV)
    switching = switching_rate(df)
    script = ("const {evaluate}=require(process.argv[1]);const [d,c]=JSON.parse(require('fs').readFileSync(0));"
              "console.log(JSON.stringify(c.map(a=>evaluate(d,...a))))")
    payload = json.dumps([page_data(), [[asdict(c), q, n, r] for c, q, n, r in CASES]])
    out = subprocess.run(["node", "-e", script, str(ROOT / "docs" / "calculator.js")],
                         input=payload, capture_output=True, text=True, check=True).stdout
    for (costs, quality, orders, rescued), page in zip(CASES, json.loads(out), strict=True):
        python = profit_decision(df, switching, costs, quality)
        value = monthly_value(df, switching, costs, quality, orders, rescued)
        assert page["decision"] == python["decision"]
        assert page["cod"] == pytest.approx(python["cod_per_order"])
        assert page["prepaid"] == pytest.approx(python["prepaid_per_order"])
        if page["breakEven"] is not None:
            assert page["breakEven"] == pytest.approx(python["break_even"])
        assert [page["remove"][k] for k in ("rate", "low", "high")] == pytest.approx(value["remove_cod"], rel=1e-3)
        assert page["rescue"] == pytest.approx(value["rescue_returns"])
