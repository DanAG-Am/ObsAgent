"""Shared Ollama client used by ObsAgent's multi-agent workflow."""

from .ollama import chat, modelo_agente, normalizar_argumentos

__all__ = ["chat", "modelo_agente", "normalizar_argumentos"]
