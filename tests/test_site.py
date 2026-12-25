"""The public page must show the same numbers as the Python analysis."""
import json
import shutil
import subprocess
from dataclasses import asdict, replace

import pytest

from cod_impact.build_site import DATA_JS, PREFIX, page_data
from cod_impact.config import ROOT, Costs
from cod_impact.policy import Scenario, compare_policies, plan_test, policy_limits, removal_decision
from cod_impact.profit import Group, Store


def _store(data):
    return Store(**{k: Group(**v) if isinstance(v, dict) else v for k, v in data.items()})


def _close(page, python):
    """Compare nested results, treating null and None as the same."""
    if isinstance(python, dict):
        return page.keys() == python.keys() and all(_close(page[k], python[k]) for k in python)
    return page is python is None or page == python or page == pytest.approx(python, abs=1e-6)


def test_page_data_is_up_to_date():
    saved = json.loads(DATA_JS.read_text(encoding="utf-8").removeprefix(PREFIX).rstrip().rstrip(";"))
    assert saved == json.loads(json.dumps(page_data())), "Run: python -m cod_impact.build_site"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_browser_calculator_matches_python():
    data = page_data()
    sample, shape = _store(data["store"]), data["valueShape"]
    other = Store(Group(0.4, 0.1, 150), Group(0.05, 0.02, 180), 900, 400, 0.6, 0.2, 0.95)
    cases = [(sample, Costs(), Scenario(), 1.0),
             (sample, Costs(gross_margin=0.20), Scenario(5, 0.6, 400, 0, 1), 0.8),
             (sample, Costs(gross_margin=0.10), Scenario(), 1.0),          # prepaid loses money
             (other, Costs(return_shipping=60, cancel_handling=8), Scenario(25, 0, 0, 6, 0.1), 1.0),
             (replace(other, switch=1.0, switch_high=1.0), Costs(), Scenario(), 1.0)]
    script = ("const {evaluate}=require(process.argv[1]);const [v,c]=JSON.parse(require('fs').readFileSync(0));"
              "console.log(JSON.stringify(c.map(a=>evaluate(...a,v))))")
    payload = json.dumps([shape, [[asdict(s), asdict(c), asdict(p), q] for s, c, p, q in cases]])
    out = subprocess.run(["node", "-e", script, str(ROOT / "docs" / "calculator.js")],
                         input=payload, capture_output=True, text=True, check=True).stdout
    for (store, costs, scenario, quality), page in zip(cases, json.loads(out), strict=True):
        decision = removal_decision(store, costs, quality)
        assert page["decision"] == decision["decision"]
        assert _close(page["breakEven"], decision["break_even"])
        assert _close(page["changes"], compare_policies(store, shape, costs, scenario, quality))
        assert _close(page["limits"], policy_limits(store, costs, scenario, quality))
        assert _close(page["test"], plan_test(store, costs, quality))
