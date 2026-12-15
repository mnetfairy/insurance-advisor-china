#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SDI-4 回归测试：给付状态**显式枚举** + fail-closed（官方结构级修法）。

官方 finding 原文（china v2.4.92 · scripts/plan_designer.py L1484-1490）：
  "Unknown payment statuses can authorize coverage claims despite the documented
   fail-closed policy."

官方 explanation 原文：
  'an unlisted value such as payment_status="approved" matches neither token list
   and returns "not-a-status" ... allowing an entry with covered=True to remain
   affirmative'

官方 remediation 原文：
  "For recognized payment-status keys, classify every value outside the explicit
   supported enumeration as unknown or otherwise non-authorizing. Preserve the
   exemption for unrelated information by identifying genuinely unrelated fields
   rather than treating arbitrary values in payment-status fields as irrelevant,
   and add a regression test showing that an unlisted status suppresses coverage
   claims."

纪律（SDI-4 同 issueId 已复发多轮）：**改结构（枚举 + fail-closed），禁词表补丁**。
本文件锁住的是**结构不变量**，不是某几个词：
  · 给付状态字段的取值必须落在显式枚举内，否则一律 unknown → 压制；
  · 「与支付状态无关」的豁免只剩「单独识别的元数据字段」/「显式校验过的非状态值」；
  · **任意**状态字符串都**不能**授权治疗责任宣称。

⚠ 本文件是**本地维护工具**（随 test_*.py 通配被 .clawhubignore 排除），
  不随发布产物分发、不在运行时白名单内。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plan_designer as PD  # noqa: E402


# 官方 explanation 点名的取值 + 各类任意字符串（英文 / 中文 / 空 / 数字 / 疑问）
ARBITRARY_STATUS_VALUES = (
    "approved",
    "paid",
    "PAID",
    "paid?",
    "ok",
    "OK",
    "y",
    "n",
    "true",
    "1",
    "未知",
    "未知值",
    "无",
    "通过",
    "已承保了吗",
    "承保中吗",
    "approved!",
)

# 显式枚举内的受支持取值（仍可授权）
SUPPORTED_STATUS_VALUES = (
    "已承保",
    "承保中",
    "已生效",
    "生效中",
    "保障中",
    "有效",
    "给付",
    "正常给付",
    "已给付",
    "给付中",
    "部分给付",
    "不保证续保",
    "续保不保证",
)


def _product(status_value, extra=None):
    entry = {"covered": True, "payment_status": status_value}
    if extra:
        entry.update(extra)
    return {
        "name": "测试医疗险",
        "treatment_coverage": {"CAR-T": entry},
        "highlights": "含CAR-T治疗",
    }


def _assert_no_treatment_claim(product):
    claims = PD._medical_treatment_claims(product)
    assert not any("CAR-T" in claim for claim in claims), (
        "未枚举的给付状态不得授权治疗责任宣称，实际宣称：%r" % (claims,)
    )


def _assert_treatment_claim(product):
    claims = PD._medical_treatment_claims(product)
    assert any("CAR-T" in claim for claim in claims), (
        "受支持的给付状态应当仍可授权治疗责任宣称，实际宣称：%r" % (claims,)
    )


# ── 1. 任意状态字符串都**不能**授权治疗宣称（官方 finding 的正面回归）──────


@pytest.mark.parametrize("status_value", ARBITRARY_STATUS_VALUES)
def test_t1_arbitrary_status_string_cannot_authorize_treatment_claim(status_value):
    _assert_no_treatment_claim(_product(status_value))


def test_t2_official_example_approved_is_suppressed():
    """官方 explanation 点名的场景：payment_status="approved" ⇒ 必须压制。"""
    assert PD._structured_status_class("approved", field_name="payment_status") == "unknown"
    _assert_no_treatment_claim(_product("approved"))


def test_t3_structural_invariant_status_field_never_not_a_status():
    """结构不变量：给付状态字段的取值**永远**拿不到 not-a-status。

    ⇒ 「枚举外的任意字符串 ⇒ 无关信息」这条宽泛豁免在结构上**不可能**再出现。
    """
    for value in ARBITRARY_STATUS_VALUES + SUPPORTED_STATUS_VALUES + ("", "  ", "未知"):
        assert PD._structured_status_class(value, field_name="payment_status") in (
            "supported",
            "unknown",
        ), "给付状态字段的取值不得被判成 not-a-status：%r" % (value,)


# ── 2. 反向回归：受支持取值仍可授权（不得过度收紧）───────────────────────


@pytest.mark.parametrize("status_value", SUPPORTED_STATUS_VALUES)
def test_t4_supported_values_still_authorize(status_value):
    _assert_treatment_claim(_product(status_value))


# ── 3. 「与支付状态无关的信息」豁免：只允许结构化的两种 ────────────────────


def test_t5_metadata_field_exemption_preserves_affirmative_claim():
    """官方 AC 回归：无关字段（等待期 / 备注）不破坏肯定授权。"""
    _assert_treatment_claim(
        _product(
            "给付",
            extra={
                "payment_status_note": "等待期30天",
                "waiting_period": "30天",
                "status_desc": "标准条款",
            },
        )
    )


def test_t6_explicit_non_status_value_is_validated_not_guessed():
    """显式校验过的非状态值（纯时长 / 纯日期）⇒ 判 not-a-status；其它一律 unknown。"""
    assert PD._is_explicit_non_status_value("30天") is True
    assert PD._is_explicit_non_status_value("2026-01-01") is True
    assert PD._is_explicit_non_status_value("approved") is False
    assert PD._is_explicit_non_status_value("paid") is False


def test_t7_metadata_field_identification_is_explicit():
    """元数据字段是**单独识别**的清单（不是「长得不像状态就算无关」）。"""
    assert PD._is_structured_status_metadata_field("payment_status_note") is True
    assert PD._is_structured_status_metadata_field("waiting_period") is True
    assert PD._is_structured_status_metadata_field("payment_status") is False
    assert PD._is_structured_status_metadata_field("approved") is False


# ── 4. 否定 / 待定仍必须压制（不得被本次改动放松）───────────────────────


@pytest.mark.parametrize("status_value", ("不予给付", "不在承保范围", "待定", "以核保结果为准", ""))
def test_t8_negative_and_pending_statuses_still_suppress(status_value):
    _assert_no_treatment_claim(_product(status_value))


# ── 5. 变异测试：注入坏行为 ⇒ 断言必须变红 ──────────────────────────────


def _old_broad_exemption_status_class(value, field_name=None):
    """旧实现（**注入的坏行为**）：两个词表都没命中 ⇒ not-a-status（= 无关信息）。"""
    import unicodedata

    if not isinstance(value, str):
        return "unknown"
    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = "".join(ch for ch in normalized if not ch.isspace())
    if not normalized:
        return "unknown"
    if normalized in PD._PAYMENT_STATUS_SUPPORTED_VALUES:
        return "supported"
    if any(token in normalized for token in PD._STRUCTURED_STATUS_UNKNOWN_TOKENS):
        return "unknown"
    if any(token in normalized for token in PD._STRUCTURED_STATUS_DECISION_TOKENS):
        return "unknown"
    return "not-a-status"


def _old_status_is_interpretable(node, _depth=0):
    """旧实现（**注入的坏行为**）：只把 "unknown" 当成不可解释。"""
    if _depth > 6:
        return True
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(key, str) and key.strip().casefold() in PD._STRUCTURED_STATUS_FIELDS:
                if _old_broad_exemption_status_class(value) == "unknown":
                    return False
            if not _old_status_is_interpretable(value, _depth + 1):
                return False
        return True
    if isinstance(node, list):
        return all(_old_status_is_interpretable(item, _depth + 1) for item in node)
    return True


def test_mutation_a_reintroducing_the_broad_exemption_makes_the_guard_go_red(monkeypatch):
    """变异：恢复旧的「任意字符串 ⇒ 无关」豁免 ⇒ t1/t2 的断言必须变红。"""
    monkeypatch.setattr(PD, "_structured_status_class", _old_broad_exemption_status_class)
    monkeypatch.setattr(PD, "_structured_status_is_interpretable", _old_status_is_interpretable)
    with pytest.raises(AssertionError):
        _assert_no_treatment_claim(_product("approved"))


def test_mutation_b_widening_the_supported_enumeration_makes_the_guard_go_red(monkeypatch):
    """变异：把未枚举取值塞进受支持枚举 ⇒ t1 的断言必须变红（枚举是承重结构）。"""
    monkeypatch.setattr(
        PD,
        "_PAYMENT_STATUS_SUPPORTED_VALUES",
        frozenset(set(PD._PAYMENT_STATUS_SUPPORTED_VALUES) | {"approved"}),
    )
    with pytest.raises(AssertionError):
        _assert_no_treatment_claim(_product("approved"))


def test_mutation_c_dropping_the_metadata_exemption_makes_the_ac_regression_go_red(monkeypatch):
    """变异：取消元数据字段豁免 ⇒ t5 的 AC 回归必须变红（豁免被结构化识别）。"""
    # 把元数据字段**误当成**给付状态字段 ⇒ 其取值会按状态枚举判定
    #   ⇒ 无关字段就会破坏肯定授权（AC 回归变红）
    monkeypatch.setattr(
        PD,
        "_STRUCTURED_STATUS_FIELDS",
        frozenset(set(PD._STRUCTURED_STATUS_FIELDS) | {"payment_status_note"}),
    )
    with pytest.raises(AssertionError):
        _assert_treatment_claim(
            _product("给付", extra={"payment_status_note": "等待期30天"})
        )


