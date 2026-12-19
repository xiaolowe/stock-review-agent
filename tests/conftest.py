import os

# 测试默认不落盘 trace；tracing 用例自己打开。
os.environ.setdefault('TRACE_ENABLED', '0')
