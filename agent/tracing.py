# -*- coding: utf-8 -*-
"""OpenTelemetry trace：本地 JSONL 默认导出，OTLP 可选。

每次 Agent 调用生成一棵 span 树：

    agent.run
      └─ agent.step
           ├─ llm.chat
           └─ tool.get_sentiment / ...

环境变量：
    TRACE_ENABLED=0            关闭 trace（测试默认关闭）
    TRACE_DIR=data/traces      JSONL 输出目录
    TRACE_JSONL=0              不写本地 JSONL，只走 OTLP
    OTEL_EXPORTER_OTLP_ENDPOINT  设置后同时批量推送 OTLP
    OTEL_EXPORTER_OTLP_HEADERS   例如 Langfuse 的 Authorization=Basic ...
    OTEL_SERVICE_NAME          默认 stock-review-agent
"""
import json
import os
import re
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from opentelemetry import trace as otel_trace
from opentelemetry.trace import Status, StatusCode, set_span_in_context
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)

FALSE = {'0', 'false', 'no', 'off'}
_lock = threading.Lock()
_provider = None
_tracer = None
_initialized = False


def enabled():
    return os.environ.get('TRACE_ENABLED', '1').strip().lower() not in FALSE


class _NoopSpan:
    def set_attribute(self, _key, _value):
        pass

    def set_status(self, _status, _description=None):
        pass

    def record_exception(self, _exc):
        pass

    def get_span_context(self):
        return otel_trace.INVALID_SPAN_CONTEXT


class JsonlSpanExporter(SpanExporter):
    """一行一个 span，便于 grep / jq，也方便以后导入 Langfuse。"""

    def __init__(self, directory=None):
        self.directory = Path(
            directory or os.environ.get('TRACE_DIR', 'data/traces')
        ).expanduser()
        self.directory.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.Lock()

    def export(self, spans):
        records = {}
        for span in spans:
            day = datetime.fromtimestamp(span.start_time / 1e9).strftime('%Y%m%d')
            records.setdefault(day, []).append(_record(span))
        with self._write_lock:
            for day, items in records.items():
                path = self.directory / f'spans-{day}.jsonl'
                with path.open('a', encoding='utf-8') as f:
                    for item in items:
                        f.write(json.dumps(item, ensure_ascii=False,
                                           default=str) + '\n')
        return SpanExportResult.SUCCESS

    def shutdown(self):
        return None


def _record(span):
    ctx = span.context
    parent = span.parent
    resource = span.resource.attributes or {}
    return {
        'trace_id': format(ctx.trace_id, '032x'),
        'span_id': format(ctx.span_id, '016x'),
        'parent_span_id': format(parent.span_id, '016x') if parent else None,
        'name': span.name,
        'service': resource.get('service.name', ''),
        'start_unix_nano': span.start_time,
        'end_unix_nano': span.end_time,
        'duration_ms': round((span.end_time - span.start_time) / 1e6, 3),
        'status': span.status.status_code.name,
        'attributes': dict(span.attributes or {}),
        'events': [
            {'name': e.name, 'unix_nano': e.timestamp,
             'attributes': dict(e.attributes or {})}
            for e in span.events
        ],
    }


def _attr(value):
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (list, tuple)) and all(
            isinstance(x, (str, int, float, bool)) for x in value):
        return list(value)
    return json.dumps(value, ensure_ascii=False, default=str)


def init_tracing(service_name=None, exporter=None, force=False):
    """初始化一次；测试可用 force=True 换掉 provider。"""
    global _provider, _tracer, _initialized
    with _lock:
        if _initialized and not force:
            return _provider
        if _provider is not None:
            try:
                _provider.shutdown()
            except Exception:
                pass
        _provider, _tracer, _initialized = None, None, True
        if not enabled() and exporter is None:
            return None

        service = (service_name or os.environ.get('OTEL_SERVICE_NAME')
                   or 'stock-review-agent')
        provider = TracerProvider(
            resource=Resource.create({'service.name': service}))
        if exporter is not None:
            provider.add_span_processor(SimpleSpanProcessor(exporter))
        elif os.environ.get('TRACE_JSONL', '1').strip().lower() not in FALSE:
            provider.add_span_processor(
                SimpleSpanProcessor(JsonlSpanExporter()))

        if os.environ.get('OTEL_EXPORTER_OTLP_ENDPOINT'):
            # 只有显式配置端点才加载 OTLP，避免离线环境产生重试噪声。
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                OTLPSpanExporter,
            )
            provider.add_span_processor(
                BatchSpanProcessor(OTLPSpanExporter()))

        _provider = provider
        _tracer = provider.get_tracer(service)
        return provider


def reset_tracing():
    """测试和重配置用：结束 provider 并清空缓存。"""
    global _provider, _tracer, _initialized
    with _lock:
        if _provider is not None:
            try:
                _provider.shutdown()
            except Exception:
                pass
        _provider, _tracer, _initialized = None, None, False


def get_tracer():
    if not _initialized:
        init_tracing()
    return _tracer


def _mark_ok(current):
    """没出错就显式标 OK，避免 span 停在 UNSET 让人误以为状态未知。"""
    try:
        if current.status.status_code is not StatusCode.ERROR:
            current.set_status(Status(StatusCode.OK))
    except Exception:  # noqa: BLE001
        pass


@contextmanager
def span(name, **attributes):
    tracer = get_tracer()
    if tracer is None:
        yield _NoopSpan()
        return
    with tracer.start_as_current_span(name) as current:
        for key, value in attributes.items():
            if value is not None:
                current.set_attribute(key, _attr(value))
        yield current
        _mark_ok(current)


@contextmanager
def detached_span(name, parent_ctx=None, **attributes):
    """不挂到当前线程上下文的 span：流式生成器在线程池里分段执行，
    attach/detach 会落到不同的 context 副本里而报错，这里显式传父子关系。"""
    tracer = get_tracer()
    if tracer is None:
        yield _NoopSpan()
        return
    current = tracer.start_span(name, context=parent_ctx)
    try:
        for key, value in attributes.items():
            if value is not None:
                current.set_attribute(key, _attr(value))
        yield current
        _mark_ok(current)
    except BaseException as exc:
        try:
            current.record_exception(exc)
            current.set_status(Status(StatusCode.ERROR, str(exc)))
        except Exception:  # noqa: BLE001
            pass
        raise
    finally:
        current.end()


def context_of(span_obj):
    if isinstance(span_obj, _NoopSpan):
        return None
    return set_span_in_context(span_obj)


def span_trace_id(span_obj):
    ctx = span_obj.get_span_context()
    return format(ctx.trace_id, '032x') if ctx.is_valid else ''


TRACE_ID_RE = re.compile(r'^[0-9a-f]{32}$')


def trace_dir():
    return Path(os.environ.get('TRACE_DIR', 'data/traces')).expanduser()


def _trim_span(row):
    attrs = {}
    for key, value in (row.get('attributes') or {}).items():
        attrs[key] = str(value)[:300]
    return {
        'name': row.get('name') or '',
        'span_id': row.get('span_id') or '',
        'parent_span_id': row.get('parent_span_id') or '',
        'duration_ms': float(row.get('duration_ms') or 0),
        'status': row.get('status') or 'UNSET',
        'start_unix_nano': int(row.get('start_unix_nano') or 0),
        'attributes': attrs,
    }


def load_trace(trace_id_value):
    """按 trace_id 读当天的 JSONL；格式不对返回 None，找不到返回空列表。"""
    if not TRACE_ID_RE.match(trace_id_value or ''):
        return None
    directory = trace_dir()
    if not directory.is_dir():
        return []
    spans = []
    for path in sorted(directory.glob('spans-*.jsonl'), reverse=True)[:7]:
        try:
            with open(path, encoding='utf-8') as f:
                for line in f:
                    if trace_id_value not in line:
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if row.get('trace_id') == trace_id_value:
                        spans.append(_trim_span(row))
        except OSError:
            continue
    spans.sort(key=lambda x: x['start_unix_nano'])
    return spans


def trace_id():
    ctx = otel_trace.get_current_span().get_span_context()
    return format(ctx.trace_id, '032x') if ctx.is_valid else ''
