"""Connecteurs vers les moteurs de modèles locaux, et leur découverte."""

from __future__ import annotations

import asyncio
import os

from .base import Chunk, Connector, ConnectorError, Done, GenOptions, Metrics, ModelInfo
from .ollama import OllamaConnector
from .openai_compat import OpenAICompatConnector

__all__ = [
    "Chunk",
    "Connector",
    "ConnectorError",
    "Done",
    "GenOptions",
    "Metrics",
    "ModelInfo",
    "OllamaConnector",
    "OpenAICompatConnector",
    "Registry",
    "parse_backends",
]

# Moteurs essayés automatiquement quand rien n'est configuré (ports par défaut).
DEFAULT_PROBES = [
    ("ollama", "ollama", "http://127.0.0.1:11434"),
    ("lmstudio", "openai", "http://127.0.0.1:1234/v1"),
]


def parse_backends(spec: str) -> list[tuple[str, str, str]]:
    """`nom=type:url,…` → [(nom, type, url)]. Ex. `ollama=ollama:http://h:11434,lms=openai:http://h:1234/v1`."""
    out = []
    for item in filter(None, (s.strip() for s in spec.split(","))):
        name, _, rest = item.partition("=")
        kind, _, url = rest.partition(":")
        if not (name and kind in ("ollama", "openai") and url):
            raise ValueError(f"moteur mal décrit : {item!r} (attendu nom=ollama|openai:url)")
        out.append((name, kind, url))
    return out


def make(name: str, kind: str, url: str) -> Connector:
    if kind == "ollama":
        return OllamaConnector(url, name=name)
    return OpenAICompatConnector(
        url, name=name, api_key=os.environ.get(f"COLISEE_{name.upper()}_KEY")
    )


class Registry:
    """Les moteurs connus. `discover()` garde ceux qui répondent et liste leurs modèles."""

    def __init__(self, connectors: list[Connector]) -> None:
        self.connectors = {c.name: c for c in connectors}

    @classmethod
    def from_env(cls) -> Registry:
        spec = os.environ.get("COLISEE_BACKENDS")
        if spec:
            entries = parse_backends(spec)
        else:
            entries = list(DEFAULT_PROBES)
            if host := os.environ.get("OLLAMA_HOST"):
                url = host if host.startswith("http") else f"http://{host}"
                entries[0] = ("ollama", "ollama", url)
        return cls([make(*e) for e in entries])

    def get(self, name: str) -> Connector:
        try:
            return self.connectors[name]
        except KeyError:
            raise ConnectorError(f"moteur inconnu : {name}") from None

    def resolve(self, ref: str) -> tuple[Connector, str]:
        """`moteur/modèle` → (connecteur, modèle). Sans préfixe : premier moteur."""
        backend, sep, model = ref.partition("/")
        if sep and backend in self.connectors:
            return self.connectors[backend], model
        return next(iter(self.connectors.values())), ref

    async def discover(self) -> dict:
        async def one(c: Connector) -> dict:
            info = {"name": c.name, "kind": c.kind, "url": c.base_url, "online": False}
            if await c.ping():
                info["online"] = True
                try:
                    info["models"] = [m.to_dict() for m in await c.list_models()]
                except Exception as e:  # un moteur cassé ne doit pas masquer les autres
                    info["error"] = str(e)
            return info

        backends = await asyncio.gather(*(one(c) for c in self.connectors.values()))
        models = [m for b in backends for m in b.get("models", [])]
        return {"backends": backends, "models": models}

    async def aclose(self) -> None:
        await asyncio.gather(*(c.aclose() for c in self.connectors.values()))
