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

# Adresses essayées pour Ollama quand rien n'est configuré : la machine elle-même, puis l'hôte
# vu depuis un conteneur Docker (Docker Desktop, puis la passerelle du pont Linux).
OLLAMA_CANDIDATES = [
    "http://127.0.0.1:11434",
    "http://host.docker.internal:11434",
    "http://172.17.0.1:11434",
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

    def __init__(self, connectors: list[Connector], autodetect: bool = False) -> None:
        self.connectors = {c.name: c for c in connectors}
        self.autodetect = autodetect

    async def locate_ollama(self) -> str | None:
        """Sans configuration explicite : trouve l'Ollama joignable parmi les adresses usuelles."""
        current = self.connectors.get("ollama")
        if not self.autodetect or current is None or await current.ping():
            return current.base_url if current else None
        for url in OLLAMA_CANDIDATES:
            if url == current.base_url:
                continue
            cand = OllamaConnector(url, name="ollama")
            if await cand.ping():
                await current.aclose()
                self.connectors["ollama"] = cand
                return url
            await cand.aclose()
        return None

    @classmethod
    def from_env(cls) -> Registry:
        if os.environ.get("COLISEE_DEMO") == "1":
            return cls([])  # mode démo : aucun moteur, combats pré-enregistrés
        spec = os.environ.get("COLISEE_BACKENDS")
        if spec:
            return cls([make(*e) for e in parse_backends(spec)])
        entries = list(DEFAULT_PROBES)
        host = os.environ.get("OLLAMA_HOST")
        if host:
            url = host if host.startswith("http") else f"http://{host}"
            entries[0] = ("ollama", "ollama", url)
        return cls([make(*e) for e in entries], autodetect=not host)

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
