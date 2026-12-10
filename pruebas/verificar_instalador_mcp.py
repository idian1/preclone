"""Prueba el MCP instalado usando la entrada que recibe Codex."""

import asyncio
import os
from pathlib import Path
import tomllib

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> None:
    configuracion = Path(os.environ["CODEX_HOME"]) / "config.toml"
    assert "# Configuración de prueba" in configuracion.read_text(encoding="utf-8")
    servidor = tomllib.loads(configuracion.read_text(encoding="utf-8"))["mcp_servers"]["preclone"]
    ruta = Path(servidor["command"])
    assert ruta.is_file() and ruta.name == "preclone.exe"
    parametros = StdioServerParameters(command=str(ruta), env={"LOCALAPPDATA": os.environ["LOCALAPPDATA"]})
    async with asyncio.timeout(90), stdio_client(parametros) as (lectura, escritura):
        async with ClientSession(lectura, escritura) as sesion:
            await sesion.initialize()
            herramientas = {herramienta.name for herramienta in (await sesion.list_tools()).tools}
            assert {"clonar_protegido", "revisar_markdown"} <= herramientas, herramientas
            resultado = await sesion.call_tool("revisar_markdown", {"repositorio": "octocat/Spoon-Knife"})
            assert not resultado.isError and resultado.structuredContent, resultado
            assert resultado.structuredContent["estado"] == "revisado", resultado
            assert resultado.structuredContent["markdown_revisados"] > 0, resultado


if __name__ == "__main__":
    asyncio.run(main())
