"""代码执行节点 - 安全沙盒执行Python代码"""
import json
from .base import BaseNode, NodeResult

# 安全的内置函数白名单
SAFE_BUILTINS = {
    "abs": abs, "all": all, "any": any, "bool": bool,
    "dict": dict, "enumerate": enumerate, "filter": filter,
    "float": float, "format": format, "frozenset": frozenset,
    "hasattr": hasattr, "hash": hash, "int": int, "isinstance": isinstance,
    "issubclass": issubclass, "iter": iter, "len": len, "list": list,
    "map": map, "max": max, "min": min, "next": next,
    "print": print, "range": range, "repr": repr, "reversed": reversed,
    "round": round, "set": set, "slice": slice, "sorted": sorted,
    "str": str, "sum": sum, "tuple": tuple, "type": type, "zip": zip,
    "True": True, "False": False, "None": None,
    "json": json,
}


class CodeNode(BaseNode):
    node_type = "code"
    label = "代码执行"
    description = "安全执行Python代码片段"

    async def execute(self, context: dict) -> NodeResult:
        """
        config:
            code: str - Python代码，通过 inputs 变量访问上游数据，
                        通过设置 output 变量返回结果
        """
        code = self.config.get("code", "")
        if not code:
            return NodeResult(success=False, error="缺少代码")

        try:
            # 构建沙盒环境
            sandbox_globals = {"__builtins__": SAFE_BUILTINS}
            sandbox_locals = {
                "inputs": context,
                "output": None,
            }

            # 注入常用模块的安全子集
            import math, re, datetime
            sandbox_globals["math"] = math
            sandbox_globals["re"] = re
            sandbox_globals["datetime"] = datetime

            exec(compile(code, "<workflow>", "exec"), sandbox_globals, sandbox_locals)

            output = sandbox_locals.get("output")
            return NodeResult(success=True, output=output)

        except Exception as e:
            return NodeResult(success=False, error=f"代码执行错误: {e}")
