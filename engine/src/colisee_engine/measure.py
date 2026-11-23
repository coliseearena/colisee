"""Un passage mesuré : flux du modèle + capteurs matériel + placement annoncé par le moteur."""

from __future__ import annotations

from collections.abc import AsyncIterator

from colisee_engine.connectors import Chunk, Connector, Done, GenOptions
from colisee_engine.hardware import Sampler


async def measured_stream(
    conn: Connector,
    model: str,
    prompt: str,
    opts: GenOptions | None = None,
    system: str | None = None,
    sampler: Sampler | None = None,
) -> AsyncIterator[Chunk | Done]:
    sampler = sampler or Sampler()
    done: Done | None = None
    async with sampler:
        async for item in conn.stream(model, prompt, opts, system):
            if isinstance(item, Done):
                done = item  # on attend la fin des capteurs avant de le renvoyer
            else:
                yield item
    if done is None:
        return
    stats = sampler.stats
    # Le modèle est encore chargé juste après le passage : c'est le moment de demander où.
    stats.placement = await conn.placement(model)
    done.hardware = stats.to_dict()
    yield done
