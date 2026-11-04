from collections import Counter, defaultdict
from threading import Lock


class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = Lock()
        self._requests: Counter[tuple[str, str, int]] = Counter()
        self._request_duration: dict[tuple[str, str], list[float]] = defaultdict(list)
        self._jobs: Counter[tuple[str, str]] = Counter()

    def observe_request(self, method: str, route: str, status: int, duration: float) -> None:
        with self._lock:
            self._requests[(method, route, status)] += 1
            values = self._request_duration[(method, route)]
            values.append(duration)
            if len(values) > 1000:
                del values[: len(values) - 1000]

    def observe_job(self, stage: str, outcome: str) -> None:
        with self._lock:
            self._jobs[(stage, outcome)] += 1

    def render(self) -> str:
        lines = [
            "# HELP voot_http_requests_total HTTP requests processed.",
            "# TYPE voot_http_requests_total counter",
        ]
        with self._lock:
            for (method, route, status), value in sorted(self._requests.items()):
                lines.append(
                    f'voot_http_requests_total{{method="{method}",route="{route}",status="{status}"}} {value}'
                )
            lines.extend(
                [
                    "# HELP voot_http_request_duration_seconds_sum HTTP request duration.",
                    "# TYPE voot_http_request_duration_seconds_sum summary",
                ]
            )
            for (method, route), values in sorted(self._request_duration.items()):
                labels = f'method="{method}",route="{route}"'
                lines.append(
                    f"voot_http_request_duration_seconds_sum{{{labels}}} {sum(values):.6f}"
                )
                lines.append(f"voot_http_request_duration_seconds_count{{{labels}}} {len(values)}")
            lines.extend(
                [
                    "# HELP voot_processing_jobs_total Processing job outcomes.",
                    "# TYPE voot_processing_jobs_total counter",
                ]
            )
            for (stage, outcome), value in sorted(self._jobs.items()):
                lines.append(
                    f'voot_processing_jobs_total{{stage="{stage}",outcome="{outcome}"}} {value}'
                )
        return "\n".join(lines) + "\n"


metrics = MetricsRegistry()
