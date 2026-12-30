import hashlib
import json
import logging
import os
import socket
import sys
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

from opentelemetry import context, metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.id_generator import RandomIdGenerator
from opentelemetry.trace import NonRecordingSpan, Span, SpanContext, Status, StatusCode, TraceFlags

current_run: ContextVar[str | None] = ContextVar("current_run", default=None)
_first_span: ContextVar[SpanContext | None] = ContextVar("first_span", default=None)
tracer = trace.get_tracer("pulli")
METRICS_EVERY_MS = 15_000


def root_of(run: str) -> SpanContext:
    digest = hashlib.sha256(f"pulli:{run}".encode()).digest()
    return SpanContext(
        trace_id=int.from_bytes(digest[:16]),
        span_id=int.from_bytes(digest[16:24]),
        is_remote=True,
        trace_flags=TraceFlags(TraceFlags.SAMPLED),
    )


class RunIds(RandomIdGenerator):
    def generate_trace_id(self) -> int:
        first = _first_span.get()
        return first.trace_id if first else super().generate_trace_id()

    def generate_span_id(self) -> int:
        first = _first_span.get()
        return first.span_id if first else super().generate_span_id()


@contextmanager
def span(name: str, **attributes: str | int | float) -> Generator[Span]:
    with tracer.start_as_current_span(name, attributes=attributes, record_exception=False) as current:
        try:
            yield current
        except Exception as error:
            current.set_status(Status(StatusCode.ERROR, type(error).__name__))
            raise


def open_trace(run: str) -> None:
    token = _first_span.set(root_of(run))
    try:
        tracer.start_span("run", context.Context(), attributes={"pulli.run": run}).end()
    finally:
        _first_span.reset(token)


@contextmanager
def within_run(run: str) -> Generator[None]:
    named = current_run.set(run)
    attached = context.attach(trace.set_span_in_context(NonRecordingSpan(root_of(run))))
    try:
        yield
    finally:
        context.detach(attached)
        current_run.reset(named)


class JsonLines(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, object] = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        if run := current_run.get():
            line |= {"run": run, "trace": f"{root_of(run).trace_id:032x}"}
        if fields := getattr(record, "fields", None):
            line |= fields
        if record.exc_info and record.exc_info[0]:
            line["error"] = record.exc_info[0].__name__
            line["where"] = self.formatException(record.exc_info)[-3000:]
        return json.dumps(line, default=str)


def _sends(kind: str) -> bool:
    return any(os.environ.get(name) for name in ("OTEL_EXPORTER_OTLP_ENDPOINT", f"OTEL_EXPORTER_OTLP_{kind}_ENDPOINT"))


def start(service: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLines())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    for name in ("httpx", "alembic", "procrastinate", "chromadb"):
        logging.getLogger(name).setLevel(logging.WARNING)
    about = Resource.create({"service.name": service, "service.instance.id": socket.gethostname()})
    provider = TracerProvider(resource=about, id_generator=RunIds())
    if _sends("TRACES"):
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    if _sends("METRICS"):
        reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=METRICS_EVERY_MS)
        metrics.set_meter_provider(MeterProvider([reader], about))
