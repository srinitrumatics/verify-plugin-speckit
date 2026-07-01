"""Registered as the 'speckit' verify.selftests suite."""
from __future__ import annotations
import os
import unittest


def run() -> unittest.TestSuite:
    return unittest.TestLoader().discover(
        start_dir=os.path.join(os.path.dirname(__file__), "tests"),
        top_level_dir=os.path.dirname(os.path.dirname(__file__)),
    )
