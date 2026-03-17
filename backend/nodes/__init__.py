from .base import BaseNode, NodeResult
from .llm import LLMNode
from .http_node import HTTPNode
from .code import CodeNode
from .condition import ConditionNode
from .template import TemplateNode

NODE_TYPES = {
    "llm": LLMNode,
    "http": HTTPNode,
    "code": CodeNode,
    "condition": ConditionNode,
    "template": TemplateNode,
}

__all__ = ["BaseNode", "NodeResult", "NODE_TYPES"]
