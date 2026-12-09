"""Almacena y valida los tokens de revisión en PostgreSQL."""

from hashlib import sha256
from secrets import token_urlsafe

import psycopg
from psycopg.rows import dict_row


class RegistroTokens:
    def __init__(self, url: str):
        self._url = url

    async def _conectar(self):
        return await psycopg.AsyncConnection.connect(
            self._url, row_factory=dict_row, autocommit=True, prepare_threshold=None, connect_timeout=5,
        )

    async def preparar(self) -> None:
        async with await self._conectar() as conexion:
            await conexion.execute("""
                CREATE TABLE IF NOT EXISTS preclone_tokens (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    nombre TEXT NOT NULL,
                    huella BYTEA NOT NULL UNIQUE,
                    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    vence_en TIMESTAMPTZ NOT NULL,
                    revocado_en TIMESTAMPTZ
                )
            """)

    async def crear(self, nombre: str, minutos: int) -> dict:
        token = token_urlsafe(32)
        async with await self._conectar() as conexion:
            resultado = await conexion.execute("""
                INSERT INTO preclone_tokens (nombre, huella, vence_en)
                VALUES (%s, %s, CURRENT_TIMESTAMP + %s * INTERVAL '1 minute')
                RETURNING id, nombre, creado_en, vence_en, revocado_en
            """, (nombre, sha256(token.encode("ascii")).digest(), minutos))
            fila = await resultado.fetchone()
        return {**fila, "token": token}

    async def listar(self) -> list[dict]:
        async with await self._conectar() as conexion:
            resultado = await conexion.execute("""
                SELECT id, nombre, creado_en, vence_en, revocado_en
                FROM preclone_tokens ORDER BY id DESC
            """)
            return await resultado.fetchall()

    async def revocar(self, identificador: int) -> bool:
        async with await self._conectar() as conexion:
            resultado = await conexion.execute("""
                UPDATE preclone_tokens
                SET revocado_en = COALESCE(revocado_en, CURRENT_TIMESTAMP)
                WHERE id = %s
            """, (identificador,))
            return resultado.rowcount == 1

    async def vigente(self, token: str) -> bool:
        async with await self._conectar() as conexion:
            resultado = await conexion.execute("""
                SELECT 1 FROM preclone_tokens
                WHERE huella = %s AND revocado_en IS NULL AND vence_en > CURRENT_TIMESTAMP
            """, (sha256(token.encode("ascii")).digest(),))
            return await resultado.fetchone() is not None
