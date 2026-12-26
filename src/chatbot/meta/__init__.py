"""Conexión con la API oficial de WhatsApp Business Platform (Cloud API de Meta).

Módulos: config (credenciales por variables de entorno), signature (firma del webhook),
parse (JSON del webhook a mensajes), client (envío y subida con httpx), media (archivos
subidos y su vigencia), simulado (emisores sin red para el modo sin credenciales).
"""
