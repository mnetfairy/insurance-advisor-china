#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SDI-4 回归：部分客户输入不得被静默补上示例档案值（fail-closed）。

🆕 2026-12-22：ClawHub 安全扫描对 insurance-advisor-china v2.4.112 报出 SDI-4
    （scripts/plan_designer.py · MEDIUM）：
    「部分客户输入被静默套用示例收入与预算值，与文档限定的『示例数据仅用于无输入演示』矛盾」。

整改口径（架构级 · 单一 canonical 解析器 + fail-closed）：
    · stdin **完全无输入** → 唯一允许使用示例档案的显式演示分支；
    · 有输入（哪怕只给部分字段）→ 必需字段缺失 → 结构化 missing-fields 错误，
      绝不回落到示例档案（35 / 男 / 500000 / 500000 / 示例 coverage_needs）。
"""
import json
import os
import subprocess
import sys

import pytest

from plan_designer import (
    EXAMPLE_PLAN_INPUT,
    REQUIRED_PLAN_INPUT_FIELDS,
    resolve_plan_input,
)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PLAN_DESIGNER = os.path.join(SCRIPT_DIR, "plan_designer.py")

# 文档（SKILL.md 调用示例）中的完整样例
FULL_INPUT = {
    "age": 35,
    "gender": "男",
    "annual_income": 500000,
    "annual_budget": 500000,
    "coverage_needs": {
        "death": 2000000,
        "critical_illness": 1500000,
        "hospital": 4000000,
    },
}


def _without(field):
    params = dict(FULL_INPUT)
    params.pop(field)
    return params


@pytest.mark.parametrize("missing", list(REQUIRED_PLAN_INPUT_FIELDS))
def test_partial_input_is_rejected_not_defaulted(missing):
    """部分输入 → 结构化缺失字段错误；示例档案的任何字段都不得出现在结果里。"""
    ok, payload = resolve_plan_input(_without(missing))
    assert ok is False
    assert payload["error_code"] == "missing_required_fields"
    assert missing in payload["missing_fields"]
    assert set(payload["required_fields"]) == set(REQUIRED_PLAN_INPUT_FIELDS)
    # 错误结果里绝不能混进示例档案的字段值
    for key in ("age", "gender", "annual_income", "annual_budget", "coverage_needs"):
        assert key not in payload


@pytest.mark.parametrize(
    "field", ["age", "gender", "annual_income", "annual_budget", "coverage_needs"]
)
def test_null_value_counts_as_missing(field):
    params = dict(FULL_INPUT)
    params[field] = None
    ok, payload = resolve_plan_input(params)
    assert ok is False
    assert payload["error_code"] == "missing_required_fields"
    assert field in payload["missing_fields"]


def test_complete_input_resolves_without_defaults():
    ok, payload = resolve_plan_input(dict(FULL_INPUT))
    assert ok is True
    assert payload == (
        FULL_INPUT["age"],
        FULL_INPUT["gender"],
        FULL_INPUT["annual_income"],
        FULL_INPUT["annual_budget"],
        FULL_INPUT["coverage_needs"],
    )


def test_example_archive_only_reachable_via_demo_branch():
    """示例档案是 is_demo 分支的专属来源，不得成为缺省回退。"""
    ok, payload = resolve_plan_input(EXAMPLE_PLAN_INPUT, is_demo=True)
    assert ok is True
    assert payload[0] == EXAMPLE_PLAN_INPUT["age"]
    assert payload[2] == EXAMPLE_PLAN_INPUT["annual_income"]

    # 同样的示例数据在非 demo 分支里也必须靠字段完整性通过，而不是靠兜底
    ok_partial, payload_partial = resolve_plan_input({"age": 35})
    assert ok_partial is False
    assert payload_partial["error_code"] == "missing_required_fields"


def test_non_dict_input_is_rejected():
    ok, payload = resolve_plan_input([1, 2, 3])
    assert ok is False
    assert payload["error_code"] == "invalid_input"


def _run_cli(stdin_text):
    return subprocess.run(
        [sys.executable, PLAN_DESIGNER],
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_cli_partial_input_exits_with_structured_error():
    proc = _run_cli(json.dumps({"age": 40, "gender": "女"}, ensure_ascii=False))
    assert proc.returncode == 1
    out = json.loads(proc.stdout)
    assert out["error_code"] == "missing_required_fields"
    assert "annual_income" in out["missing_fields"]
    assert "annual_budget" in out["missing_fields"]
    # 不得生成任何方案（更不得用示例收入/预算编出一套方案）
    assert "基础版" not in proc.stdout
    assert "标准版" not in proc.stdout
    assert "全面版" not in proc.stdout


def test_cli_no_input_keeps_labelled_demo_branch():
    proc = _run_cli("")
    assert "示例数据" in proc.stderr
    assert proc.returncode == 0
    plans = json.loads(proc.stdout)
    assert "基础版" in plans
