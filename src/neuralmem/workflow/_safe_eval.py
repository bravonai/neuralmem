"""AST 白名单条件求值器 —— 替代 workflow 中原来的动态代码执行路径。

只允许以下 AST 节点:
- 字面量(数字 / 字符串 / 布尔 / None)
- 变量引用(在 names 字典中查找)
- 比较: ==, !=, <, <=, >, >=, in, not in
- 布尔: and, or
- 一元: not, +, -

任何其他构造(属性访问、函数调用、下标、列表/字典/解析、import、dunder
访问)在 AST 遍历阶段就会被拒绝, 不会进入实际求值。

设计:与 workflow.engine / workflow.executor 中原来的 _evaluate_condition
保持完全一致的对外语义 —— 出错或表达式不安全时返回 False, 不抛异常给调用者。
"""
from __future__ import annotations

import ast
from collections.abc import Mapping
from typing import Any

_ALLOWED_NODES: tuple[type[ast.AST], ...] = (
    ast.Expression,
    ast.Compare, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
    ast.In, ast.NotIn,
    ast.BoolOp, ast.And, ast.Or,
    ast.UnaryOp, ast.Not, ast.UAdd, ast.USub,
    ast.Constant, ast.Name, ast.Load,
)

_COMPARE_OPS = {
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
    ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b,
    ast.Gt: lambda a, b: a > b,
    ast.GtE: lambda a, b: a >= b,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}


class UnsafeExpression(ValueError):
    """表达式包含被禁的 AST 节点。"""


def _walk_check(tree: ast.AST) -> None:
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise UnsafeExpression(
                f"Disallowed AST node: {type(node).__name__}",
            )


def _eval_node(node: ast.AST, names: Mapping[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in names:
            raise NameError(node.id)
        return names[node.id]
    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand, names)
        if isinstance(node.op, ast.Not):
            return not operand
        if isinstance(node.op, ast.USub):
            return -operand
        if isinstance(node.op, ast.UAdd):
            return +operand
        raise UnsafeExpression(f"Unsupported unary op: {type(node.op).__name__}")
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            result: Any = True
            for v in node.values:
                result = _eval_node(v, names)
                if not result:
                    return result
            return result
        if isinstance(node.op, ast.Or):
            result = False
            for v in node.values:
                result = _eval_node(v, names)
                if result:
                    return result
            return result
        raise UnsafeExpression(f"Unsupported bool op: {type(node.op).__name__}")
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, names)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = _eval_node(comparator, names)
            cmp = _COMPARE_OPS.get(type(op))
            if cmp is None:
                raise UnsafeExpression(
                    f"Unsupported compare op: {type(op).__name__}",
                )
            if not cmp(left, right):
                return False
            left = right
        return True
    raise UnsafeExpression(f"Unsupported node: {type(node).__name__}")


def safe_eval_condition(expression: str, context: Mapping[str, Any]) -> bool:
    """求值 workflow 条件表达式。任何错误或不安全构造都返回 False。

    保持与原 workflow.engine / workflow.executor 中实现完全一致的对外语义:
    - "true" / "1" / "yes" → True (大小写不敏感)
    - "false" / "0" / "no" → False
    - "has:KEY"            → KEY in context
    - 其他: 按 AST 白名单求值, 仅 __node_* 前缀的变量可见

    Args:
        expression: 表达式字符串。
        context: 节点输出上下文。仅 __node_ 前缀的键可在表达式中引用。

    Returns:
        bool 求值结果; 出错或不安全则 False。
    """
    expr = (expression or "").strip()
    if not expr:
        return False
    low = expr.lower()
    if low in ("true", "1", "yes"):
        return True
    if low in ("false", "0", "no"):
        return False
    if expr.startswith("has:"):
        return expr[4:] in context

    safe_names = {k: v for k, v in context.items() if k.startswith("__node_")}
    try:
        tree = ast.parse(expr, mode="eval")
        _walk_check(tree)
        return bool(_eval_node(tree.body, safe_names))
    except Exception:
        return False
