from msie_kit.cost import billed_responses, describe


def test_billed_responses_follow_measured_runs():
    assert 200 <= billed_responses(100) <= 240
    assert 24_500 <= billed_responses(21_675) <= 26_500


def test_the_estimate_names_where_its_rate_comes_from():
    assert "$1.41" in describe(100, 0.0065, True) and "your organization's rate" in describe(100, 0.0065, True)
    assert "standard rate" in describe(100, 0.0065, False)
