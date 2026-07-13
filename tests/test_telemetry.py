from opentelemetry import trace

from chemistry_video.telemetry import current_traceparent, normalize_otlp_traces_endpoint


def test_otlp_base_endpoint_is_normalized_to_trace_signal_path():
    assert (
        normalize_otlp_traces_endpoint("http://otel-collector:4318")
        == "http://otel-collector:4318/v1/traces"
    )
    assert (
        normalize_otlp_traces_endpoint("https://telemetry.example/v1/traces/")
        == "https://telemetry.example/v1/traces"
    )


def test_active_span_can_be_serialized_for_background_work():
    with trace.get_tracer(__name__).start_as_current_span("submit"):
        traceparent = current_traceparent()
    assert traceparent is not None
    assert traceparent.startswith("00-")
