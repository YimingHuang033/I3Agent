"""STITCH-adapted baseline.

This is the lightweight adaptation, not the official DSPy/Qdrant pipeline.
It uses contextual labels plus local dense retrieval over observed history.
If the embedding model is missing it raises ``BlockedError`` rather than
silently falling back to the native assistant.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import Action, BlockedError, Method, Observation, public_view
from .policy import ACTION_SCHEMA


class StitchMethod(Method):
    method_id = "stitch"

    def __init__(self, model: Any, config: dict[str, Any] | None = None, journal: Any = None):
        super().__init__(model, config, journal)
        self._embedder = None

    def _embedding_path(self) -> Path:
        root = Path(__file__).resolve().parents[1]
        configured = self.config.get("embedding_path") or "vendor/models/Qwen3-Embedding-0.6B"
        path = Path(configured)
        return path if path.is_absolute() else root / path

    def _get_embedder(self):
        if self._embedder is not None:
            return self._embedder
        path = self._embedding_path()
        if not path.exists():
            raise BlockedError(
                f"STITCH-adapted requires a local embedding model at {path}; "
                "download Qwen3-Embedding-0.6B or set methods.stitch.embedding_path"
            )
        try:
            from sentence_transformers import SentenceTransformer
        except Exception as error:  # pragma: no cover - dependency gate
            raise BlockedError(f"sentence-transformers is required for STITCH-adapted: {error}") from error
        self._embedder = SentenceTransformer(str(path), device=self.config.get("device", "cpu"))
        return self._embedder

    def retrieve(self, public: dict[str, Any], state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        notes: dict[str, dict[str, Any]] = state.setdefault("notes", {})
        for event in public.get("history", []):
            event_id = event.get("id")
            if not event_id or event_id in notes:
                continue
            if event.get("role") == "system":
                continue
            note = self.model.json(
                "Construct a contextual memory snippet from this observed event using prior labels "
                "for stable scopes and reference resolution. Return "
                '{"context_scope":"...","event_types":["..."],"target":"...",'
                '"functional_type_seeds":["..."],"summary":"grounded event summary"}. '
                "Do not invent personal facts.",
                {"event": event, "prior_notes": notes},
            )
            notes[event_id] = dict(note, original=event)
        query_events = [e for e in public.get("history", []) if e.get("role") != "system"]
        if not query_events:
            return public, state
        query = str(query_events[-1].get("content") or "")
        embedder = self._get_embedder()
        candidate_ids = list(notes)
        vectors = embedder.encode(
            [query] + [str(notes[key].get("summary") or "") for key in candidate_ids],
            normalize_embeddings=True,
        )
        import numpy as np

        scores = (vectors[1:] @ vectors[0]).tolist()
        ordered = sorted(zip(candidate_ids, scores), key=lambda item: item[1], reverse=True)
        top_k = int(self.config.get("retrieval_top_k", 5))
        selected = [key for key, _score in ordered[:top_k]]
        view = dict(public)
        view["retrieved_memories"] = [notes[key] for key in selected]
        # Keep the current event even when it was not retrieved.
        view["history"] = [query_events[-1]]
        if self.journal is not None:
            self.journal.add("retrieval", method=self.method_id, selected=selected)
        return view, state

    def act(self, observation: Observation, repair: dict[str, Any] | None = None) -> Action:
        public = public_view(observation)
        if repair:
            public["repair"] = repair
        view, self.state = self.retrieve(public, self.state)
        return self.model.json(  # type: ignore[return-value]
            "Execute the current request using the retrieved valid evidence. Return one action. " + ACTION_SCHEMA,
            view,
        )

    def finish(self, public_trace: list[dict[str, Any]]) -> dict[str, Any] | None:
        return {"method": self.method_id, "notes": len(self.state.get("notes", {}))}
