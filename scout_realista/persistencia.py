from __future__ import annotations

import json
from pathlib import Path

from .jogador import Jogador


def salvar_jogadores(jogadores: list[Jogador], caminho_arquivo: str | Path) -> None:
    caminho = Path(caminho_arquivo)
    caminho.parent.mkdir(parents=True, exist_ok=True)

    with caminho.open("w", encoding="utf-8") as arquivo:
        json.dump([jogador.to_dict() for jogador in jogadores], arquivo, ensure_ascii=False, indent=2)


def carregar_jogadores(caminho_arquivo: str | Path) -> list[Jogador]:
    caminho = Path(caminho_arquivo)

    if not caminho.exists():
        return []

    with caminho.open("r", encoding="utf-8") as arquivo:
        dados = json.load(arquivo)

    return [Jogador.from_dict(item) for item in dados]