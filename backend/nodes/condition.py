"""条件分支节点"""
import json
import re
from .base import BaseNode, NodeResult


class ConditionNode(BaseNode):
    node_type = "condition"
    label = "条件分支"
    description = "根据条件判断走不同分支"

    async def execute(self, context: dict) -> NodeResult:
        """
        config:
            conditions: list of {field, operator, value}
                field: "{{node_id.output.xxx}}" 引用
                operator: eq / neq / gt / lt / gte / lte / contains / not_contains / is_empty / is_not_empty
                value: 比较值
            logic: "and" / "or" (default "and")

        output: {"branch": "true" / "false", "matched": [...]}
        边通过 source_handle = "true" / "false" 来区分分支
        """
        conditions = self.config.get("conditions", [])
        logic = self.config.get("logic", "and")

        if not conditions:
            return NodeResult(success=True, output={"branch": "true", "matched": []})

        results = []
        for cond in conditions:
            field_raw = cond.get("field", "")
            field_val = self.resolve_variables(field_raw, context)
            operator = cond.get("operator", "eq")
            compare_val = cond.get("value", "")

            matched = self._evaluate(field_val, operator, compare_val)
            results.append(matched)

        if logic == "or":
            final = any(results)
        else:
            final = all(results)

        branch = "true" if final else "false"
        return NodeResult(
            success=True,
            output={"branch": branch, "matched": results},
        )

    def _evaluate(self, field_val: str, operator: str, compare_val: str) -> bool:
        try:
            if operator == "eq":
                return str(field_val) == str(compare_val)
            elif operator == "neq":
                return str(field_val) != str(compare_val)
            elif operator == "gt":
                return float(field_val) > float(compare_val)
            elif operator == "lt":
                return float(field_val) < float(compare_val)
            elif operator == "gte":
                return float(field_val) >= float(compare_val)
            elif operator == "lte":
                return float(field_val) <= float(compare_val)
            elif operator == "contains":
                return str(compare_val) in str(field_val)
            elif operator == "not_contains":
                return str(compare_val) not in str(field_val)
            elif operator == "is_empty":
                return not field_val or field_val == "None"
            elif operator == "is_not_empty":
                return bool(field_val) and field_val != "None"
            else:
                return False
        except (ValueError, TypeError):
            return False
