from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


ATRIBUTOS_GRAFICO_PADRAO = ("Velocidade", "Chute", "Passe", "Drible", "Defesa", "Físico")


def _gerar_slug(nome: str, clube_atual: str, nacionalidade: str, posicao: str) -> str:
    base = f"{nome}-{clube_atual}-{nacionalidade}-{posicao}"
    slug = []
    ultimo_hifen = False

    for caractere in base.lower():
        if caractere.isalnum():
            slug.append(caractere)
            ultimo_hifen = False
        elif not ultimo_hifen:
            slug.append("-")
            ultimo_hifen = True

    return "".join(slug).strip("-")


def _normalizar_atributos(atributos: dict[str, Any]) -> dict[str, int]:
    normalizados: dict[str, int] = {}

    for atributo in ATRIBUTOS_GRAFICO_PADRAO:
        valor = atributos.get(atributo, 0)
        try:
            inteiro = int(round(float(valor)))
        except (TypeError, ValueError):
            inteiro = 0
        normalizados[atributo] = max(0, min(100, inteiro))

    return normalizados


@dataclass(slots=True)
class Jogador:
    nome: str
    idade: int
    nacionalidade: str
    valor_mercado: float
    clube_atual: str
    posicao: str
    atributos_grafico: dict[str, int] = field(default_factory=dict)
    id: str = field(init=False)

    def __post_init__(self) -> None:
        self.id = _gerar_slug(self.nome, self.clube_atual, self.nacionalidade, self.posicao)
        self.valor_mercado = float(self.valor_mercado)
        self.idade = int(self.idade)
        self.atributos_grafico = _normalizar_atributos(self.atributos_grafico)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "nome": self.nome,
            "idade": self.idade,
            "nacionalidade": self.nacionalidade,
            "valor_mercado": self.valor_mercado,
            "clube_atual": self.clube_atual,
            "posicao": self.posicao,
            "atributos_grafico": self.atributos_grafico,
        }

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> "Jogador":
        jogador = cls(
            nome=dados["nome"],
            idade=dados["idade"],
            nacionalidade=dados["nacionalidade"],
            valor_mercado=dados["valor_mercado"],
            clube_atual=dados["clube_atual"],
            posicao=dados["posicao"],
            atributos_grafico=dados.get("atributos_grafico", {}),
        )

        if "id" in dados and dados["id"]:
            jogador.id = str(dados["id"])

        return jogador