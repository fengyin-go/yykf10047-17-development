"""测试统一用独立的临时数据库，避免污染 runtime/workbench.sqlite3。"""
from __future__ import annotations

import os
import tempfile

# 必须在任何 app.store 导入之前设置，store 初始化时就会读取这个路径。
os.environ.setdefault("WORKBENCH_DB", tempfile.mktemp(prefix="workbench-test-", suffix=".sqlite3"))
