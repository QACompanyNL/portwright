"""
Robot Framework transformation engine.

This module provides AST-based transformations for converting Robot Framework
test files from SeleniumLibrary to Browser library (Playwright-based).
"""

from .dependency_analyzer import DependencyAnalyzer, DependencyGraph
from .transformer import RobotFrameworkTransformer

__all__ = ["RobotFrameworkTransformer", "DependencyAnalyzer", "DependencyGraph"]
