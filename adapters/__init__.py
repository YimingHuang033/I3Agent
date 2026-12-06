"""Benchmark adapters isolating native environments behind public Observation/Action contracts."""

from .base import BenchmarkAdapter, strip_hidden_fields
from .lifesim import LifeSimAdapter
from .mempa import MemPAAdapter
from .pi import PiBenchAdapter
from .vita import VitaBenchAdapter

ADAPTER_REGISTRY: dict[str, type[BenchmarkAdapter]] = {
    "pi": PiBenchAdapter,
    "vita": VitaBenchAdapter,
    "mempa": MemPAAdapter,
    "lifesim": LifeSimAdapter,
}


def create_adapter(benchmark: str, repo_root: str) -> BenchmarkAdapter:
    if benchmark not in ADAPTER_REGISTRY:
        raise ValueError(f"unknown benchmark: {benchmark!r}; available={sorted(ADAPTER_REGISTRY)}")
    return ADAPTER_REGISTRY[benchmark](repo_root=repo_root)


__all__ = [
    "ADAPTER_REGISTRY",
    "BenchmarkAdapter",
    "LifeSimAdapter",
    "MemPAAdapter",
    "PiBenchAdapter",
    "VitaBenchAdapter",
    "create_adapter",
    "strip_hidden_fields",
]
