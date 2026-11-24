"""Types communs à tous les connecteurs : un modèle, un morceau de flux, les mesures d'un passage.

Les mesures « client » (ttft, tok/s) sont prises de la même façon pour tous les moteurs, depuis
Colisée : ce sont elles qu'on compare. Les mesures « serveur » (quand le moteur les donne) servent
de contrôle et de complément (temps de chargement, tokens du prompt).
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from typing import Literal, Protocol


@dataclass(frozen=True)
class ModelInfo:
    backend: str
    name: str
    family: str | None = None
    parameter_size: str | None = None
    quantization: str | None = None
    size_bytes: int | None = None
    context_length: int | None = None

    @property
    def ref(self) -> str:
        """Identifiant unique dans Colisée : `moteur/modèle`."""
        return f"{self.backend}/{self.name}"

    def to_dict(self) -> dict:
        return {**asdict(self), "ref": self.ref}


@dataclass(frozen=True)
class GenOptions:
    """Paramètres imposés à tous les combattants (mêmes valeurs pour tous)."""

    temperature: float | None = None
    seed: int | None = None
    max_tokens: int | None = None
    think: bool | None = None  # None = comportement par défaut du modèle
    top_k: int | None = None
    top_p: float | None = None
    repeat_penalty: float | None = None
    num_ctx: int | None = None  # Ollama : taille du contexte


@dataclass(frozen=True)
class Chunk:
    """Un morceau de texte du flux. `reasoning` = la réflexion des modèles qui « pensent »."""

    text: str
    kind: Literal["content", "reasoning"] = "content"


@dataclass
class Metrics:
    # Mesurées par Colisée, identiques pour tous les moteurs.
    ttft_s: float | None = None  # requête envoyée → premier token (contenu ou réflexion)
    total_s: float = 0.0  # requête envoyée → fin du flux
    gen_s: float | None = None  # premier token → dernier token
    tokens: int = 0  # tokens générés (compte serveur si dispo, sinon morceaux reçus)
    tokens_source: Literal["serveur", "client"] = "client"
    tok_s: float | None = None  # tokens / gen_s
    # Données renvoyées par le moteur, si disponibles.
    load_s: float | None = None  # chargement du modèle en mémoire
    prompt_tokens: int | None = None
    server_tok_s: float | None = None
    finish_reason: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Done:
    """Dernier élément d'un flux."""

    metrics: Metrics
    text: str = ""
    reasoning: str = ""
    hardware: dict | None = None  # rempli par `measured_stream`


@dataclass
class Stopwatch:
    """Chronomètre partagé par tous les connecteurs, pour des mesures comparables."""

    start: float = field(default_factory=time.perf_counter)
    first: float | None = None
    last: float | None = None
    chunks: int = 0

    def tick(self) -> None:
        now = time.perf_counter()
        if self.first is None:
            self.first = now
        self.last = now
        self.chunks += 1

    def finish(self, m: Metrics, server_tokens: int | None) -> Metrics:
        end = time.perf_counter()
        m.total_s = end - self.start
        if self.first is not None:
            m.ttft_s = self.first - self.start
        if server_tokens is not None:
            m.tokens, m.tokens_source = server_tokens, "serveur"
        else:
            m.tokens, m.tokens_source = self.chunks, "client"
        if self.first is not None and self.last is not None and self.last > self.first:
            m.gen_s = self.last - self.first
            # Le premier token est compté dans le ttft : on mesure le débit sur les suivants.
            m.tok_s = max(m.tokens - 1, 0) / m.gen_s
        return m


class ConnectorError(RuntimeError):
    pass


class Connector(Protocol):
    name: str
    kind: str
    base_url: str

    async def ping(self) -> bool: ...

    async def list_models(self) -> list[ModelInfo]: ...

    def stream(
        self, model: str, prompt: str, opts: GenOptions | None = None, system: str | None = None
    ) -> AsyncIterator[Chunk | Done]: ...

    async def placement(self, model: str) -> dict | None: ...

    async def aclose(self) -> None: ...


def build_messages(prompt: str, system: str | None) -> list[dict]:
    msgs = [{"role": "system", "content": system}] if system else []
    return [*msgs, {"role": "user", "content": prompt}]
