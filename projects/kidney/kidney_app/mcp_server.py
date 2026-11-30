"""Expose the local research simulator as an MCP tool over stdio."""
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from .app import KidneyApp
from .clinical import Patient


def create_mcp_server(model_dir, output, provider='ollama', llm='qwen3.5:4b'):
    service = KidneyApp(model_dir, output, provider=provider, llm=llm)
    server = FastMCP('kidney')

    @server.tool()
    async def simulate_scenario(
        request: Annotated[str, Field(min_length=1, max_length=4000)],
        patient: dict | None = None,
        hours: Annotated[int, Field(strict=True, ge=1, le=48)] = 48,
        trajectories: Annotated[int, Field(strict=True, ge=1, le=1000)] = 100,
        seed: Annotated[int, Field(strict=True)] = 42,
    ) -> dict[str, Any]:
        """Run one or compare two explicitly specified vancomycin research scenarios.

        Use wording such as “Ванкомицин 10 мг однократно в начале, инфузия
        30 минут” or “Ванкомицин 10 мг в начале, затем 5 мг раз в 3,5 часа,
        инфузия 30 минут”. Include infusion durations. Omitting patient uses
        the demo profile. Results include a verified plan, statistics and
        a report for a simulation using a synthetic-data model. Show the user
        any clarification requested in the result.
        """
        return await service.run(request, Patient(**(patient or {})), hours, trajectories, seed)

    return server
