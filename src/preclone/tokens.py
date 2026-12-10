"""Almacena y valida los tokens de revisión en PostgreSQL."""

from hashlib import sha256
from secrets import token_urlsafe

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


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
            await conexion.execute("ALTER TABLE preclone_tokens ADD COLUMN IF NOT EXISTS huella_aprobacion BYTEA")
            await conexion.execute("""
                CREATE TABLE IF NOT EXISTS preclone_codigos_oauth (
                    codigo BYTEA PRIMARY KEY,
                    acceso BYTEA NOT NULL REFERENCES preclone_tokens (huella) ON DELETE CASCADE,
                    datos JSONB NOT NULL,
                    vence_en TIMESTAMPTZ NOT NULL
                )
            """)

    async def crear_codigo_oauth(self, codigo: bytes, acceso: bytes, datos: dict) -> bool:
        async with await self._conectar() as conexion:
            await conexion.execute("DELETE FROM preclone_codigos_oauth WHERE vence_en <= CURRENT_TIMESTAMP")
            resultado = await conexion.execute("""
                INSERT INTO preclone_codigos_oauth (codigo, acceso, datos, vence_en)
                SELECT %s, huella, %s, LEAST(vence_en, CURRENT_TIMESTAMP + INTERVAL '90 seconds')
                FROM preclone_tokens
                WHERE huella = %s AND revocado_en IS NULL AND vence_en > CURRENT_TIMESTAMP
            """, (codigo, Jsonb(datos), acceso))
            return resultado.rowcount == 1

    async def leer_codigo_oauth(self, codigo: bytes) -> dict | None:
        async with await self._conectar() as conexion:
            resultado = await conexion.execute("""
                SELECT datos, EXTRACT(EPOCH FROM vence_en) AS vencimiento
                FROM preclone_codigos_oauth WHERE codigo = %s AND vence_en > CURRENT_TIMESTAMP
            """, (codigo,))
            return await resultado.fetchone()

    async def consumir_codigo_oauth(self, codigo: bytes) -> dict | None:
        async with await self._conectar() as conexion:
            resultado = await conexion.execute("""
                DELETE FROM preclone_codigos_oauth AS c USING preclone_tokens AS t
                WHERE c.codigo = %s AND c.acceso = t.huella AND c.vence_en > CURRENT_TIMESTAMP
                  AND t.revocado_en IS NULL AND t.vence_en > CURRENT_TIMESTAMP
                RETURNING t.huella, EXTRACT(EPOCH FROM t.vence_en) AS vencimiento
            """, (codigo,))
            return await resultado.fetchone()

    async def crear(self, nombre: str, minutos: int) -> dict:
        token = token_urlsafe(32)
        clave_aprobacion = token_urlsafe(32)
        async with await self._conectar() as conexion:
            resultado = await conexion.execute("""
                INSERT INTO preclone_tokens (nombre, huella, huella_aprobacion, vence_en)
                VALUES (%s, %s, %s, CURRENT_TIMESTAMP + %s * INTERVAL '1 minute')
                RETURNING id, nombre, creado_en, vence_en, revocado_en
            """, (nombre, sha256(token.encode("ascii")).digest(),
                  sha256(clave_aprobacion.encode("ascii")).digest(), minutos))
            fila = await resultado.fetchone()
        return {**fila, "token": token, "clave_aprobacion": clave_aprobacion}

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
        return await self.vigente_por_huella(sha256(token.encode("ascii")).digest())

    async def vigente_por_huella(self, huella: bytes, clave_aprobacion: str | None = None) -> bool:
        huella_aprobacion = sha256(clave_aprobacion.encode("utf-8")).digest() if clave_aprobacion is not None else None
        async with await self._conectar() as conexion:
            resultado = await conexion.execute("""
                SELECT 1 FROM preclone_tokens
                WHERE huella = %s AND revocado_en IS NULL AND vence_en > CURRENT_TIMESTAMP
                  AND (%s::bytea IS NULL OR huella_aprobacion = %s)
            """, (huella, huella_aprobacion, huella_aprobacion))
            return await resultado.fetchone() is not None
