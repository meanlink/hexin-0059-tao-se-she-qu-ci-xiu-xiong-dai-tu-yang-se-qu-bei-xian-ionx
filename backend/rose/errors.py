"""蔷薇领线模块自带的领域错误，避免依赖需要外部环境变量的 core 包。"""
from __future__ import annotations


class RoseError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail
