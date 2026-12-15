#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SDI-4 回归测试：结构化给付状态的**统一深度上限**（fail-closed）。

官方 finding 原文（china v2.4.93 · scripts/plan_designer.py L1492-1493）：
  "Nested unknown payment statuses bypass the documented fail-closed coverage
   check."

官方 remediation 原文：
  "Return False when the status-validation depth limit is exceeded, propagating
   an ambiguous state that suppresses coverage claims and produces a
   verification limitation. Prefer a shared, explicitly validated schema and
   consistent depth limits across all structured-coverage checks. Add
   regression tests with covered=True and unknown payment statuses at depths
   six, seven, eight, and beyond the maximum."

纪律（SDI-4 同 issueId 已复发多轮）：**改结构（统一深度上限 + fail-closed）**，
禁词表补丁。本文件锁住的是**结构不变量**：
  · 结构化承保检查**共用**同一个深度上限常量；
  · 超过上限 ⇒ **fail-closed**（不可解释 → False → ambiguous → 压制肯定性承保证言）；
  · 超限传播的是 **ambiguous**（不是 contradictory）⇒ 与官方 remediation 口径一致；
  · 深度上限之内的未枚举状态同样必须压制（枚举仍是承重结构）。

⚠ 本文件是**本地维护工具**（随 test_*.py 通配被 .clawhubignore 排除），
不随发布产物分发、不在运行时白名单内。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plan_designer as PD  # noqa: E402


def _nested_entry(status_value, depth):
    """构造嵌套条目：含 payment_status 的 dict 恰好处在递归深度 depth。

    顶层保留 covered=True ⇒ 条目自身的承保决定仍是 affirmative
    ⇒ 压制只能来自「状态可解释性检查」，不会被「无决定字段」短路。
    """
    node = {"covered": True, "payment_status": status_value}
    for _ in range(depth):
        node = {"covered": True, "nested": node}
    return node


def _product(status_value, depth):
    return {
        "name": "测试医疗险",
        "treatment_coverage": {"CAR-T": _nested_entry(status_value, depth)},
        "highlights": "含CAR-T治疗",
    }


def _assert_no_treatment_claim(product):
    claims = PD._medical_treatment_claims(product)
    assert not any("CAR-T" in claim for claim in claims), (
        "未枚举 / 超深的给付状态不得授权治疗责任宣称，实际宣称：%r" % (claims,)
    )


def _assert_treatment_claim(product):
    claims = PD._medical_treatment_claims(product)
    assert any("CAR-T" in claim for claim in claims), (
        "受支持的给付状态应当仍可授权治疗责任宣称，实际宣称：%r" % (claims,)
    )


# ── 1. 深度上限之内：未枚举状态仍必须压制 ────────────────────────────────


@pytest.mark.parametrize("depth", [0, 1, 2, 3, 4, 5, 6])
def test_t1_unknown_status_is_suppressed_within_depth_limit(depth):
    _assert_no_treatment_claim(_product("approved", depth))


# ── 2. 深度上限之外（深度 7 / 8 / 9 / 更深）⇒ fail-closed ⇒ 仍必须压制 ────


@pytest.mark.parametrize("depth", [7, 8, 9, 20])
def test_t2_unknown_status_beyond_depth_limit_is_suppressed(depth):
    """旧实现 `if _depth > 6: return True` ⇒ 超深嵌套被当成「可解释」⇒ 绕过 fail-closed。"""
    _assert_no_treatment_claim(_product("approved", depth))


@pytest.mark.parametrize("depth", [6, 7, 8, 9])
def test_t3_depth_limit_is_fail_closed(depth):
    """深度上限（含其外）⇒ _structured_status_is_interpretable 必须返回 False。"""
    entry = _nested_entry("approved", depth)
    assert PD._structured_status_is_interpretable(entry) is False


def test_t4_depth_limit_constant_is_shared():
    """所有结构化承保检查必须共用**同一个**深度上限常量。"""
    assert isinstance(PD._STRUCTURED_STATUS_MAX_DEPTH, int)
    assert PD._STRUCTURED_STATUS_MAX_DEPTH > 0


# ── 3. 超限传播的是 ambiguous（官方口径），不得是 contradictory ──────────


@pytest.mark.parametrize("depth", [7, 8, 9])
def test_t5_depth_limit_propagates_ambiguous(depth):
    """官方 remediation：超限 ⇒ 传播 **ambiguous**（压制 + 核查局限）。"""
    entry = _nested_entry("approved", depth)
    assert PD._structured_value_state(entry) == "ambiguous"


# ── 4. 受支持状态在深度上限内仍可授权（不得过度收紧）──────────────────────


def test_t6_supported_status_still_authorizes():
    _assert_treatment_claim(_product("已承保", 1))


# ── 5. 变异测试：注入坏行为 ⇒ 断言必须变红 ───────────────────────────────


def _old_status_is_interpretable(node, _depth=0):
    """旧实现（**注入的坏行为**）：超深 ⇒ 当作可解释（绕过 fail-closed）。"""
    if _depth > 6:
        return True
    if isinstance(node, dict):
        for key, value in node.items():
            if (
                isinstance(key, str)
                and key.strip().casefold() in PD._STRUCTURED_STATUS_FIELDS
            ):
                if PD._structured_status_class(value, field_name=key) != "supported":
                    return False
            if not _old_status_is_interpretable(value, _depth + 1):
                return False
        return True
    if isinstance(node, list):
        return all(_old_status_is_interpretable(item, _depth + 1) for item in node)
    return True


def test_mutation_a_restoring_the_old_depth_bypass_makes_the_guard_go_red(monkeypatch):
    """变异：恢复「超深 ⇒ 可解释」⇒ 深度 7 的压制断言必须变红。"""
    monkeypatch.setattr(
        PD, "_structured_status_is_interpretable", _old_status_is_interpretable
    )
    with pytest.raises(AssertionError):
        _assert_no_treatment_claim(_product("approved", 7))
