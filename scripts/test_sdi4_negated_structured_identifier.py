#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SDI-4 回归：否定式结构化重疾标识（否定键 + 值为 True）不得被当成肯定承保证据。

官方 2026-12-10 公开复扫（insurance-advisor-china v2.4.81 · Excessive Agency · MEDIUM）

  finding 原文：
    "L5325-L5333 can validate a negated structured benefit identifier as
     affirmative critical-illness coverage."
  explanation 原文：
    "The documented policy says affirmative structured decisions accompanied by
     exclusion evidence must be treated as contradictory and suppressed
     (L1286-L1288). However, a dictionary entry such as
     coverage_items={\"不保重疾保险金\": true} passes coverage-subject binding,
     while _structured_value_state receives only True and never examines the
     negated key; record-level text scanning also omits dictionary keys.
     Consequently, _crx_ci_claim_state can mark this contradictory benefit as
     allowed, enabling affirmative critical-illness benefit text in the generated
     plan."
  remediation 原文：
    "Validate structured identifiers for negation and uncertainty in addition to
     informational context and subject binding before accepting their
     affirmative values. Combine identifier evidence with the value's decision
     state, suppress contradictory or unresolved entries, propagate a
     verification limitation, and add regression tests for negated dictionary
     keys with true values."

另含 2026-12-10 同轮官方 ai v2.4.86 finding 的**同源缺陷**（外科式移植）：
  「前缀式结构化除外」（\"excluded CAR-T\"）此前被吞 → 本文件一并守卫。

本文件的每条断言都**能真红**（每条都带**反向对照**）。

用法：
    python3 scripts/test_sdi4_negated_structured_identifier.py
    python3 -m pytest -q scripts/test_sdi4_negated_structured_identifier.py
退出码 0 = 全部通过。
"""

import ast
import importlib.util
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPT_DIR, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pd = _load_module("plan_designer_sdi4_negated_ident", "plan_designer.py")

PLAN_DESIGNER = os.path.join(SCRIPT_DIR, "plan_designer.py")

_CI_BASE = {
    "name": "SDI4-SYNTH-否定式重疾标识",
    "type": "重疾险",
    "subtype": "重疾险",
    "key_benefits": ["重疾保险金"],
}

_MED_BASE = {
    "name": "SDI4-SYNTH-前缀式除外",
    "type": "医疗险",
    "subtype": "百万医疗",
    "key_benefits": ["含CAR-T治疗"],
}


def _fn_ast(src, fname):
    _sig, body = _ast_fn_src(src, fname)
    assert body, "源码级：定位不到 %s 函数体" % fname
    fn = ast.parse(body).body[0]
    doc_node = None
    if (fn.body and isinstance(fn.body[0], ast.Expr)
            and isinstance(fn.body[0].value, ast.Constant)
            and isinstance(fn.body[0].value.value, str)):
        doc_node = fn.body[0]
    return fn, doc_node


def _fn_calls(src, fname, callee):
    fn, doc = _fn_ast(src, fname)
    for node in ast.walk(fn):
        if node is doc:
            continue
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id == callee:
                return True
            if isinstance(f, ast.Attribute) and f.attr == callee:
                return True
    return False


def _ast_fn_src(src, name):
    """按函数名精确取 (sig, body)（与 ai 库同一套实现）。"""
    try:
        tree = ast.parse(src)
    except Exception:
        return None, None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            seg = ast.get_source_segment(src, node)
            if seg is None:
                return None, None
            try:
                sig = ast.get_source_segment(src, node.args)
            except Exception:
                sig = None
            return sig, seg
    return None, None


# ==================================================================
# ① 否定键 + 值为 True → 不得授权重疾宣称（官方 remediation 主用例）
# ==================================================================
def test_negated_dictionary_key_with_true_value_is_suppressed():
    product = dict(_CI_BASE)
    product["coverage_items"] = {"不保重疾保险金": True}

    # 结构化重疾覆盖状态必须是**自相矛盾**（不是 ambiguous、不是 affirmative）
    state = pd._crx_ci_structured_coverage_state(product)
    assert state == "contradictory", (
        "否定式结构化重疾标识未被判为 contradictory：%r" % (state,))

    claim = pd._crx_ci_claim_state(product)
    assert claim["allowed"] is False, (
        "否定式结构化重疾标识仍被当作肯定承保证据：%r" % (claim,))
    assert claim["validated"] is False, (
        "否定式结构化重疾标识仍被判为已验证：%r" % (claim,))

    # 必须**透出核验限制**（官方 remediation：propagate a verification limitation）
    limitation = claim["limitation"]
    assert limitation, "否定式结构化重疾标识未透出核验限制：%r" % (claim,)
    assert "重疾" in (limitation.get("reason") or ""), (
        "核验限制理由未点名重疾保障：%r" % (limitation,))

    # 反向对照：肯定键 + 值为 True → 仍必须能授权（断言不恒真）
    ok = dict(_CI_BASE)
    ok["coverage_items"] = {"重疾保险金": True}
    assert pd._crx_ci_claim_state(ok)["allowed"] is True, (
        "反向对照失败：肯定键 + True 应当能授权重疾宣称：%r"
        % (pd._crx_ci_claim_state(ok),))


# ==================================================================
# ② 否定键 + 否定值 → 判 negative（不得被当成肯定）
# ==================================================================
def test_negated_dictionary_key_with_negative_value_is_negative():
    product = dict(_CI_BASE)
    product["coverage_items"] = {"不保重疾保险金": False}
    state = pd._crx_ci_structured_coverage_state(product)
    assert state in ("negative", "contradictory"), (
        "否定键 + 否定值未被压制：%r" % (state,))
    assert pd._crx_ci_claim_state(product)["allowed"] is False, (
        "否定键 + 否定值仍被当作肯定承保证据：%r"
        % (pd._crx_ci_claim_state(product),))


# ==================================================================
# ③ 存疑标识 → 不得授权（官方 remediation：negation **and** uncertainty）
# ==================================================================
def test_uncertain_structured_identifier_is_not_affirmative():
    product = dict(_CI_BASE)
    product["coverage_items"] = {"重疾保险金待核实": True}
    state = pd._crx_ci_structured_coverage_state(product)
    assert state == "ambiguous", (
        "存疑式结构化重疾标识未被压制：%r" % (state,))
    assert pd._crx_ci_claim_state(product)["allowed"] is False, (
        "存疑式结构化重疾标识仍被当作肯定承保证据：%r"
        % (pd._crx_ci_claim_state(product),))


# ==================================================================
# ④ 前缀式结构化除外（ai v2.4.86 同源缺陷 · 外科式移植）
# ==================================================================
def test_prefix_form_structured_exclusion_suppresses_claim():
    allowed = pd._medical_treatment_claims(dict(_MED_BASE))
    assert "CAR-T" in allowed, (
        "反向对照失败：未压制的记录本应能宣称 CAR-T，实际 %r" % (allowed,))

    denied = dict(_MED_BASE)
    denied["covered_treatments"] = ["excluded CAR-T"]
    state = pd._structured_bare_string_state("excluded CAR-T", "car-t")
    assert state == "negative", (
        "前缀式除外未判为 negative（显式除外信号被吞）：%r" % (state,))
    claims = pd._medical_treatment_claims(denied)
    assert "CAR-T" not in claims, (
        "前缀式除外后仍对外宣称 CAR-T：%r" % (claims,))
    lim = pd._medical_treatment_unverified_limitation(denied)
    assert lim and "CAR-T" in (lim.get("reason") or ""), (
        "限制通道未如实报告被压制的 CAR-T：%r" % (lim,))


# ==================================================================
# ⑤ 标识边界反例 → **不得**误压制 CAR-T（零回归）
# ==================================================================
def test_identifier_boundary_is_preserved():
    for boundary in ("CAR-TX excluded", "excluded CAR-TX", "CAR-TX 除外"):
        product = dict(_MED_BASE)
        product["covered_treatments"] = [boundary]
        claims = pd._medical_treatment_claims(product)
        assert "CAR-T" in claims, (
            "标识边界被破坏：%r 误压制了 CAR-T（claims=%r）" % (boundary, claims))
        assert pd._structured_authority_denies(product, "CAR-T") is False, (
            "标识边界被破坏：%r 触发了结构化压制闸" % (boundary,))

    assert pd._strip_leading_negation("excluded CAR-T") == "CAR-T"
    assert pd._strip_leading_negation("CAR-TX excluded") == "CAR-TX excluded"
    assert pd._strip_leading_negation("excluded") == "excluded"
    assert pd._strip_leading_negation("不保CAR-T治疗") == "不保CAR-T治疗"


# ==================================================================
# ⑥ 源码级守卫：前缀剥离必须**真的**接在「规范化之前」的那一步
# ==================================================================
def _runtime_source():
    """**运行时源码（合并）** —— plan_designer.py + crx_ci_claims.py + crx_ci_scope.py

    🆕 2026-12-11：`_crx_ci_*` 簇拆到独立模块后，源码级断言不能再只读
    plan_designer.py 一个文件（`_crx_ci_structured_coverage_state` 等已搬家）→
    改为读**整个运行时**的合并源码：断言语义不变（代码仍在运行时里），
    只是不再绑定「必须写在 plan_designer.py 这一个文件里」。
    """
    chunks = []
    for _name in ("plan_designer.py", "crx_ci_claims.py", "crx_ci_scope.py"):
        _path = os.path.join(SCRIPT_DIR, _name)
        if os.path.isfile(_path):
            with open(_path, "r", encoding="utf-8") as _stream:
                chunks.append(_stream.read())
    return "\n".join(chunks)

def test_source_uses_leading_negation_strip_before_normalize():
    src = _runtime_source()
    assert _fn_calls(src, "_structured_bare_string_state",
                      "_strip_leading_negation"), (
        "源码级：`_structured_bare_string_state` 未调用前缀否定剥离")
    assert _fn_calls(src, "_structured_bare_string_state",
                      "_strip_trailing_negation"), (
        "源码级：`_structured_bare_string_state` 未调用尾部否定剥离")
    _sig, body = _ast_fn_src(src, "_strip_leading_negation")
    assert body, "源码级：`_strip_leading_negation` 未定义"
    assert "_STRUCTURED_NEGATION_TOKENS" in body, (
        "源码级：前缀剥离未复用既有 `_STRUCTURED_NEGATION_TOKENS`")
    # 否定式标识校验必须接在结构化重疾状态判定里
    assert _fn_calls(src, "_crx_ci_structured_coverage_state",
                      "_structured_text_is_negative"), (
        "源码级：结构化重疾状态判定未校验标识的否定语义")
    assert _fn_calls(src, "_crx_ci_structured_coverage_state",
                      "_structured_text_is_uncertain"), (
        "源码级：结构化重疾状态判定未校验标识的存疑语义")


def _run_all():
    failures = []
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("  [PASS] %s" % name)
            except AssertionError as e:
                failures.append((name, str(e)))
                print("  [FAIL] %s: %s" % (name, e))
    print("\n%d 项失败" % len(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(_run_all())
