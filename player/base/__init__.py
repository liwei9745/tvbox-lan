# -*- coding: utf-8 -*-
"""让 `from base.spider import Spider` 可用。"""
from .spider import Spider  # noqa: F401

__all__ = ["Spider"]
