"""Persistencia en SQLite (stdlib). WAL, una conexión protegida por un lock.

Guarda solo: id de chat, texto de mensaje y estado. Sin nombres ni datos extra.
Las fechas se guardan como texto ISO en UTC con microsegundos, así las comparaciones
de orden y de vencimiento funcionan como texto.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from chatbot.contracts import (
    ChatState,
    Handoff,
    InboundMessage,
    MessageKind,
    OutboundFile,
    OutboundText,
    Referral,
)

# Estado de cada mensaje entrante: pendiente (aún no decidido), procesado (decidido y guardado), fallido
# (no se pudo guardar tras los reintentos; hay caso error_interno) y caducado (demasiado viejo para responder).
ESTADOS_MENSAJE = ("pendiente", "procesado", "fallido", "caducado")
COLUMNA_ESTADO = (
    "estado TEXT NOT NULL DEFAULT 'pendiente' "
    "CHECK (estado IN ('pendiente', 'procesado', 'fallido', 'caducado'))"
)
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS messages (
    external_id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    received_at TEXT NOT NULL,
    referral_headline TEXT,
    processed_at TEXT,
    outcome TEXT,
    {COLUMNA_ESTADO}
);
CREATE INDEX IF NOT EXISTS ix_messages_chat ON messages (chat_id);
CREATE TABLE IF NOT EXISTS chat_state (
    chat_id TEXT PRIMARY KEY,
    json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('text', 'file')),
    chat_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    reply_to TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT NOT NULL,
    last_error TEXT,
    provider_message_id TEXT,
    created_at TEXT NOT NULL,
    first_attempt_at TEXT,
    sent_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_outbox_due ON outbox (kind, status, chat_id, id);
CREATE TABLE IF NOT EXISTS handoffs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_handoffs_chat ON handoffs (chat_id, status);
CREATE TABLE IF NOT EXISTS media_cache (
    asset_key TEXT PRIMARY KEY,
    media_id TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""

REFERRALS_SCHEMA = """
CREATE TABLE IF NOT EXISTS referrals (
    chat_id TEXT PRIMARY KEY,
    headline TEXT,
    source_url TEXT,
    first_seen TEXT
);
"""


def to_db(moment: datetime) -> str:
    """Datetime aware -> texto ISO en UTC con microsegundos (ordenable como texto)."""
    if moment.tzinfo is None:
        raise ValueError("la fecha debe tener zona horaria")
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def from_db(raw: str) -> datetime:
    return datetime.fromisoformat(raw).astimezone(timezone.utc)


def state_to_json(state: ChatState) -> str:
    data = {
        "chat_id": state.chat_id,
        "course_id": state.course_id,
        "handoff_open": state.handoff_open,
        "bot_paused": state.bot_paused,
        "unknown_count": state.unknown_count,
        "awaiting_course": state.awaiting_course,
        "last_inbound_at": to_db(state.last_inbound_at) if state.last_inbound_at else None,
        "pausado_desde": to_db(state.pausado_desde) if state.pausado_desde else None,
    }
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def state_from_json(raw: str) -> ChatState:
    data = json.loads(raw)
    last = data.get("last_inbound_at")
    pausa = data.get("pausado_desde")
    return ChatState(
        chat_id=data["chat_id"],
        course_id=data.get("course_id"),
        handoff_open=bool(data.get("handoff_open", False)),
        bot_paused=bool(data.get("bot_paused", False)),
        unknown_count=int(data.get("unknown_count", 0)),
        last_inbound_at=from_db(last) if last else None,
        awaiting_course=bool(data.get("awaiting_course", False)),
        pausado_desde=from_db(pausa) if pausa else None,
    )


@dataclass(frozen=True)
class OutboxItem:
    id: int
    kind: str  # "text" | "file"
    chat_id: str
    payload: dict[str, Any]
    reply_to: str | None
    attempts: int
    created_at: datetime


class Store:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self._path = str(path)
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self._path, check_same_thread=False, isolation_level=None, timeout=30)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            self._migrar()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _migrar(self) -> None:
        """Añade messages.estado a bases creadas antes de esta versión. Idempotente: solo ALTER si falta la columna.

        Los mensajes que ya tenían processed_at quedan 'procesado'; el resto, 'pendiente'.
        """
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            columnas = {fila["name"] for fila in self._conn.execute("PRAGMA table_info(messages)").fetchall()}
            if "estado" not in columnas:
                self._conn.execute(f"ALTER TABLE messages ADD COLUMN {COLUMNA_ESTADO}")
                self._conn.execute("UPDATE messages SET estado = 'procesado' WHERE processed_at IS NOT NULL")
            self._conn.execute("COMMIT")
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise

    # --- mensajes entrantes -------------------------------------------------
    def record_inbound(self, msg: InboundMessage, *, caso: Handoff | None = None, now: datetime | None = None) -> bool:
        """Guarda el mensaje y, si trae anuncio, su anuncio de origen, en una sola transacción.

        Con `caso`, el mensaje queda procesado (el bot no le responde) y el caso se abre en la misma
        transacción: si algo falla, no queda ni el mensaje ni el caso y el webhook responde error para que
        Meta reintente. `now` fija la hora del procesado y del caso (por defecto, la de recepción).
        False si ese external_id ya existe (duplicado): en ese caso no se toca nada más.
        """
        # ASSUMPTION (SUPUESTOS #38): se guarda el titular del anuncio para retomar lotes; no se guarda el identificador de clic.
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                insertado = self._insertar_mensaje_tx(msg)
                if insertado and msg.referral is not None:
                    self._insertar_referido_tx(
                        msg.chat_id, msg.referral.headline, msg.referral.source_url, msg.received_at
                    )
                if insertado and caso is not None:
                    momento = now if now is not None else msg.received_at
                    self._conn.execute(
                        "UPDATE messages SET estado = 'procesado', processed_at = ?, outcome = 'handoff' "
                        "WHERE external_id = ?",
                        (to_db(momento), msg.external_id),
                    )
                    self._open_handoff_tx(msg.chat_id, caso.reason, caso.summary, momento)
                    estado = self._load_state_tx(msg.chat_id)
                    estado.last_inbound_at = max(
                        [t for t in (estado.last_inbound_at, msg.received_at) if t is not None]
                    )
                    self._save_state_tx(estado)
                self._conn.execute("COMMIT")
                return insertado
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def _insertar_mensaje_tx(self, msg: InboundMessage) -> bool:
        cur = self._conn.execute(
            "INSERT OR IGNORE INTO messages (external_id, chat_id, kind, text, received_at, referral_headline) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                msg.external_id,
                msg.chat_id,
                msg.kind.value,
                msg.text,
                to_db(msg.received_at),
                msg.referral.headline if msg.referral else None,
            ),
        )
        return cur.rowcount == 1

    def unprocessed_inbound(self) -> list[InboundMessage]:
        """Mensajes pendientes o fallidos (para retomarlos tras un reinicio, o al pasar de off a live)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT external_id, chat_id, kind, text, received_at, referral_headline "
                "FROM messages WHERE estado IN ('pendiente', 'fallido') ORDER BY rowid"
            ).fetchall()
        return [_row_to_inbound(r) for r in rows]

    def mensajes_sin_terminar(self, external_ids: Sequence[str]) -> int:
        """Cuántos de esos mensajes siguen pendientes o fallidos."""
        if not external_ids:
            return 0
        marcas = ",".join("?" * len(external_ids))
        with self._lock:
            fila = self._conn.execute(
                f"SELECT COUNT(*) AS n FROM messages WHERE external_id IN ({marcas}) "
                "AND estado IN ('pendiente', 'fallido')",
                tuple(external_ids),
            ).fetchone()
        return int(fila["n"])

    def marcar_fallidos(self, external_ids: Sequence[str]) -> None:
        """Deja los mensajes como fallidos: no se guardaron. Siguen sin processed_at y se retoman al reiniciar."""
        if not external_ids:
            return
        marcas = ",".join("?" * len(external_ids))
        with self._lock:
            self._conn.execute(
                f"UPDATE messages SET estado = 'fallido' WHERE external_id IN ({marcas}) AND processed_at IS NULL",
                tuple(external_ids),
            )

    def mensajes_desde(self, chat_id: str, desde: datetime | None, limite: int = 200) -> list[dict[str, Any]]:
        """Mensajes del chat recibidos desde `desde` (sin límite inferior si es None), en orden, como máximo `limite`
        (los más recientes)."""
        sql = "SELECT external_id, kind, text, received_at, estado FROM messages WHERE chat_id = ?"
        params: list[Any] = [chat_id]
        if desde is not None:
            sql += " AND received_at >= ?"
            params.append(to_db(desde))
        sql += " ORDER BY rowid DESC LIMIT ?"
        params.append(int(limite))
        with self._lock:
            filas = self._conn.execute(sql, params).fetchall()
        return [dict(f) for f in reversed(filas)]

    def contar_mensajes_desde(self, chat_id: str, desde: datetime | None) -> int:
        """Cuántos mensajes del chat se recibieron desde `desde` (sin límite)."""
        sql = "SELECT COUNT(*) AS n FROM messages WHERE chat_id = ?"
        params: list[Any] = [chat_id]
        if desde is not None:
            sql += " AND received_at >= ?"
            params.append(to_db(desde))
        with self._lock:
            return int(self._conn.execute(sql, params).fetchone()["n"])

    def chats_pausados(self) -> list[ChatState]:
        """Chats que un asesor tomó (bot_paused), el más antiguo primero."""
        with self._lock:
            filas = self._conn.execute("SELECT json FROM chat_state").fetchall()
        pausados = [estado for estado in (state_from_json(f["json"]) for f in filas) if estado.bot_paused]
        return sorted(pausados, key=lambda e: (e.pausado_desde is None, e.pausado_desde or e.chat_id))

    def chat_of(self, external_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT chat_id FROM messages WHERE external_id = ?", (external_id,)).fetchone()
        return row["chat_id"] if row else None

    def messages_rows(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute("SELECT * FROM messages ORDER BY rowid").fetchall()]

    # --- estado del chat ----------------------------------------------------
    def load_state(self, chat_id: str) -> ChatState:
        with self._lock:
            return self._load_state_tx(chat_id)

    def save_state(self, state: ChatState) -> None:
        with self._lock:
            self._save_state_tx(state)

    def _load_state_tx(self, chat_id: str) -> ChatState:
        row = self._conn.execute("SELECT json FROM chat_state WHERE chat_id = ?", (chat_id,)).fetchone()
        return state_from_json(row["json"]) if row else ChatState(chat_id=chat_id)

    def _save_state_tx(self, state: ChatState) -> None:
        self._conn.execute(
            "INSERT INTO chat_state (chat_id, json) VALUES (?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET json = excluded.json",
            (state.chat_id, state_to_json(state)),
        )

    # --- escritura atómica de un lote --------------------------------------
    def apply_batch(
        self,
        chat_id: str,
        state: ChatState,
        external_ids: Sequence[str],
        outcome: str,
        texts: Sequence[OutboundText],
        files: Sequence[OutboundFile],
        handoffs: Sequence[Handoff],
        now: datetime,
        *,
        caducados: Sequence[str] = (),
    ) -> None:
        """Guarda estado, salidas, casos y marca mensajes como procesados, en una sola transacción.

        `caducados` son mensajes de external_ids que no se respondieron por antigüedad: quedan 'caducado'
        (con el mismo outcome del lote). El resto queda 'procesado'.
        """
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._save_state_tx(state)
                for text in texts:
                    self._insert_outbox(
                        "text", text.chat_id, {"body": text.body}, text.reply_to, now
                    )
                for file in files:
                    self._insert_outbox(
                        "file",
                        file.chat_id,
                        {"asset_key": file.asset_key, "caption": file.caption},
                        file.reply_to,
                        now,
                    )
                for handoff in handoffs:
                    self._open_handoff_tx(handoff.chat_id, handoff.reason, handoff.summary, now)
                caducados_lote = set(caducados)
                vigentes = [eid for eid in external_ids if eid not in caducados_lote]
                caducos = [eid for eid in external_ids if eid in caducados_lote]
                for ids, estado in ((vigentes, "procesado"), (caducos, "caducado")):
                    if ids:
                        marcas = ",".join("?" * len(ids))
                        self._conn.execute(
                            f"UPDATE messages SET processed_at = ?, outcome = ?, estado = ? "
                            f"WHERE external_id IN ({marcas})",
                            (to_db(now), outcome, estado, *ids),
                        )
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def _insert_outbox(
        self, kind: str, chat_id: str, payload: dict[str, Any], reply_to: str | None, now: datetime
    ) -> int:
        stamp = to_db(now)
        cur = self._conn.execute(
            "INSERT INTO outbox (kind, chat_id, payload_json, reply_to, status, attempts, next_attempt_at, created_at) "
            "VALUES (?, ?, ?, ?, 'pending', 0, ?, ?)",
            (kind, chat_id, json.dumps(payload, ensure_ascii=False), reply_to, stamp, stamp),
        )
        return int(cur.lastrowid)

    # --- casos para asesor ---------------------------------------------------
    def open_handoff(self, chat_id: str, reason: str, summary: str, now: datetime) -> int:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                handoff_id = self._open_handoff_tx(chat_id, reason, summary, now)
                self._conn.execute("COMMIT")
                return handoff_id
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def _open_handoff_tx(self, chat_id: str, reason: str, summary: str, now: datetime) -> int:
        """Un solo caso abierto por chat: si ya hay uno, se actualiza su resumen."""
        row = self._conn.execute(
            "SELECT id FROM handoffs WHERE chat_id = ? AND status = 'open' ORDER BY id DESC LIMIT 1", (chat_id,)
        ).fetchone()
        if row:
            handoff_id = int(row["id"])
            self._conn.execute("UPDATE handoffs SET summary = ? WHERE id = ?", (summary, handoff_id))
        else:
            cur = self._conn.execute(
                "INSERT INTO handoffs (chat_id, reason, summary, status, created_at) VALUES (?, ?, ?, 'open', ?)",
                (chat_id, reason, summary, to_db(now)),
            )
            handoff_id = int(cur.lastrowid)
        estado = self._load_state_tx(chat_id)
        if not estado.handoff_open:
            estado.handoff_open = True
            self._save_state_tx(estado)
        return handoff_id

    def open_handoffs(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, chat_id, reason, summary, created_at FROM handoffs WHERE status = 'open' ORDER BY id"
            ).fetchall()
        return [dict(r) for r in rows]

    def handoff_rows(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute("SELECT * FROM handoffs ORDER BY id").fetchall()]

    def close_handoffs(self, chat_id: str) -> int:
        """Cierra los casos abiertos del chat (el asesor terminó). Devuelve cuántos cerró."""
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE handoffs SET status = 'closed' WHERE chat_id = ? AND status = 'open'", (chat_id,)
            )
            return int(cursor.rowcount)

    # --- anuncios de origen (tabla referrals; la lee el módulo de métricas) ----
    def asegurar_referidos(self) -> None:
        """Crea la tabla referrals si no existe (así las métricas la encuentran aunque no haya filas)."""
        with self._lock:
            self._conn.execute(REFERRALS_SCHEMA)

    def record_referral(
        self, chat_id: str, headline: str | None, source_url: str | None, first_seen: datetime
    ) -> bool:
        """Guarda el anuncio de origen del chat la primera vez. True si quedó guardado; no sobrescribe.

        El pipeline no lo usa: el anuncio se guarda en la misma transacción que el mensaje (record_inbound).
        """
        with self._lock:
            return self._insertar_referido_tx(chat_id, headline, source_url, first_seen)

    def _insertar_referido_tx(
        self, chat_id: str, headline: str | None, source_url: str | None, first_seen: datetime
    ) -> bool:
        # ASSUMPTION (SUPUESTOS #38): solo titular y URL del anuncio; nunca el identificador de clic.
        self._conn.execute(REFERRALS_SCHEMA)
        cur = self._conn.execute(
            "INSERT OR IGNORE INTO referrals (chat_id, headline, source_url, first_seen) VALUES (?, ?, ?, ?)",
            (chat_id, headline, source_url, to_db(first_seen)),
        )
        return cur.rowcount == 1

    def referral_rows(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'referrals'"
            ).fetchone():
                return []
            return [dict(r) for r in self._conn.execute("SELECT * FROM referrals ORDER BY first_seen").fetchall()]

    # --- cola de salida ------------------------------------------------------
    def due_outbox(self, kind: str, now: datetime, exclude_ids: Sequence[int] = (), limit: int = 1) -> list[OutboxItem]:
        """Ítems listos para enviar, en orden FIFO global.

        Dentro de un mismo chat solo sale el pendiente más antiguo: así un reintento
        no deja que un mensaje posterior del mismo chat se envíe antes.
        """
        sql = (
            "SELECT o.* FROM outbox AS o WHERE o.kind = ? AND o.status = 'pending' AND o.next_attempt_at <= ? "
            "AND NOT EXISTS (SELECT 1 FROM outbox AS p WHERE p.kind = o.kind AND p.chat_id = o.chat_id "
            "AND p.status = 'pending' AND p.id < o.id)"
        )
        params: list[Any] = [kind, to_db(now)]
        if exclude_ids:
            sql += f" AND o.id NOT IN ({','.join('?' * len(exclude_ids))})"
            params.extend(exclude_ids)
        sql += " ORDER BY o.id LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [_row_to_outbox(r) for r in rows]

    def mark_attempt(self, item_id: int, now: datetime) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE outbox SET first_attempt_at = COALESCE(first_attempt_at, ?) WHERE id = ?",
                (to_db(now), item_id),
            )

    def mark_sent(self, item_id: int, provider_message_id: str, now: datetime) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE outbox SET status = 'sent', provider_message_id = ?, sent_at = ?, "
                "attempts = attempts + 1, last_error = NULL WHERE id = ?",
                (provider_message_id, to_db(now), item_id),
            )

    def mark_retry(self, item_id: int, error: str, next_attempt_at: datetime) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE outbox SET attempts = attempts + 1, last_error = ?, next_attempt_at = ? WHERE id = ?",
                (error, to_db(next_attempt_at), item_id),
            )

    def mark_failed(self, item_id: int, error: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE outbox SET status = 'failed', attempts = attempts + 1, last_error = ? WHERE id = ?",
                (error, item_id),
            )

    def pending_count(self, kind: str | None = None) -> int:
        with self._lock:
            if kind is None:
                row = self._conn.execute("SELECT COUNT(*) AS n FROM outbox WHERE status = 'pending'").fetchone()
            else:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM outbox WHERE status = 'pending' AND kind = ?", (kind,)
                ).fetchone()
        return int(row["n"])

    def outbox_rows(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute("SELECT * FROM outbox ORDER BY id").fetchall()]

    # --- caché de archivos subidos a Meta -----------------------------------
    def media_get(self, asset_key: str) -> tuple[str, datetime] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT media_id, expires_at FROM media_cache WHERE asset_key = ?", (asset_key,)
            ).fetchone()
        return (row["media_id"], from_db(row["expires_at"])) if row else None

    def media_put(self, asset_key: str, media_id: str, uploaded_at: datetime, expires_at: datetime) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO media_cache (asset_key, media_id, uploaded_at, expires_at) VALUES (?, ?, ?, ?)",
                (asset_key, media_id, to_db(uploaded_at), to_db(expires_at)),
            )

    def media_subidas(self) -> dict[str, datetime]:
        """Fecha de subida de cada archivo guardado, por clave."""
        with self._lock:
            filas = self._conn.execute("SELECT asset_key, uploaded_at FROM media_cache").fetchall()
        return {fila["asset_key"]: from_db(fila["uploaded_at"]) for fila in filas}

    def media_delete(self, asset_key: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM media_cache WHERE asset_key = ?", (asset_key,))


def _row_to_inbound(row: sqlite3.Row) -> InboundMessage:
    headline = row["referral_headline"]
    return InboundMessage(
        external_id=row["external_id"],
        chat_id=row["chat_id"],
        kind=MessageKind(row["kind"]),
        text=row["text"],
        received_at=from_db(row["received_at"]),
        referral=Referral(headline=headline) if headline else None,
    )


def _row_to_outbox(row: sqlite3.Row) -> OutboxItem:
    return OutboxItem(
        id=int(row["id"]),
        kind=row["kind"],
        chat_id=row["chat_id"],
        payload=json.loads(row["payload_json"]),
        reply_to=row["reply_to"],
        attempts=int(row["attempts"]),
        created_at=from_db(row["created_at"]),
    )
