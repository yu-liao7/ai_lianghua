"""Explicit tool registry prevents an LLM from reaching arbitrary functions."""
class ToolRegistry:
    def __init__(self): self._tools = {}
    def register(self, name, handler, *, mutating=False): self._tools[name] = (handler, mutating)
    def call(self, name, **kwargs):
        if name not in self._tools: raise PermissionError(f"工具未授权: {name}")
        return self._tools[name][0](**kwargs)
    def names(self): return sorted(self._tools)
