import os
import sys
from pathlib import Path

# 让 `import rose` 在仓库任意位置可解析，并与生产一致使用绝对导入。
BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import pytest

from rose import storage


@pytest.fixture()
def db(tmp_path):
    path = os.path.join(tmp_path, "rose_test.db")
    storage.init_db(path)
    conn = storage.connect(path)
    try:
        yield conn
    finally:
        conn.close()
