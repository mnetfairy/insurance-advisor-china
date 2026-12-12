import pytest

from needs_analyzer import _validate_financial_inputs


def base():
    return {
        "age": 35, "annual_income": 200000, "annual_expense": 100000,
        "annual_budget": 30000, "mortgage_balance": 0,
        "has_family": False, "family_members": 1,
        "has_child": False, "child_age": None,
        "has_house_mortgage": False,
        "existing_coverage": {"医疗险": 0},
    }


@pytest.mark.parametrize("field,value", [
    ("annual_income", float("nan")),
    ("annual_expense", float("inf")),
    ("annual_budget", True),
    ("mortgage_balance", -1),
    ("age", 35.5),
    ("age", 121),
    ("child_age", 7.5),
    ("existing_coverage", None),
    ("existing_coverage", {"医疗险": float("inf")}),
    ("existing_coverage", {"医疗险": -1}),
    ("has_child", "yes"),
    ("family_members", True),
])
def test_rejects_invalid_financial_and_profile_inputs(field, value):
    params = base()
    params[field] = value
    with pytest.raises(ValueError):
        _validate_financial_inputs(params)


def test_child_requires_valid_age():
    params = base()
    params["has_child"] = True
    params["child_age"] = None
    with pytest.raises(ValueError, match="child_age"):
        _validate_financial_inputs(params)


def test_valid_profile_is_accepted():
    assert _validate_financial_inputs(base()) == base()
