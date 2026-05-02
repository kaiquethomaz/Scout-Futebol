from __future__ import annotations

from dataclasses import dataclass, field
import unicodedata
from typing import Any, Iterable

from .busca import buscar_rumores
from .jogador import Jogador


def _normalizar_nome_clube(nome_clube: str) -> str:
    texto = unicodedata.normalize("NFKD", nome_clube)
    texto = "".join(caractere for caractere in texto if not unicodedata.combining(caractere))
    return " ".join(texto.replace("-", " ").strip().lower().split())


@dataclass(slots=True)
class PerfilSocialClube:
    nome_clube: str
    teto_salarial: float
    teto_valor_mercado: float
    faixa_idade_preferida: tuple[int, int]
    nacionalidades_preferenciais: set[str] = field(default_factory=set)
    historico_idade: str = "equilibrado"
    ticket_medio_transferencia: float = 0.0

    def combina_com(
        self,
        jogador: Jogador,
        contexto_clube: dict[str, Any] | None = None,
        direcao: str = "entrada",
    ) -> float:
        nota = 0.0
        contexto_clube = contexto_clube or {}

        if direcao == "saida":
            if self.historico_idade == "jovem" and jogador.idade > 28:
                nota += 1.2
            elif self.historico_idade == "veterano" and jogador.idade < 24:
                nota += 0.8

            idade_media = contexto_clube.get("idade_media_elenco")
            if isinstance(idade_media, (int, float)) and idade_media > 0:
                if jogador.idade >= idade_media + 2:
                    nota += 1.4
                elif jogador.idade <= idade_media - 4:
                    nota -= 0.5

            if jogador.valor_mercado >= self.teto_valor_mercado * 0.7:
                nota += 1.2
            else:
                nota += 0.3

            if self.ticket_medio_transferencia and jogador.valor_mercado >= self.ticket_medio_transferencia:
                nota += 0.8
        else:
            if jogador.valor_mercado > self.teto_valor_mercado:
                excesso = jogador.valor_mercado - self.teto_valor_mercado
                penalidade = min(6.0, (excesso / max(self.teto_valor_mercado, 1)) * 10)
                nota -= penalidade
            else:
                margem = 1 - (jogador.valor_mercado / max(self.teto_valor_mercado, 1))
                nota += 2.5 * margem

            idade_minima, idade_maxima = self.faixa_idade_preferida
            if idade_minima <= jogador.idade <= idade_maxima:
                nota += 3.5
            elif jogador.idade < idade_minima:
                nota += max(0.0, 2.0 - (idade_minima - jogador.idade) * 0.25)
            else:
                nota += max(0.0, 2.0 - (jogador.idade - idade_maxima) * 0.35)

            if self.historico_idade == "jovem":
                nota += 0.7 if jogador.idade <= 24 else -0.4
            elif self.historico_idade == "veterano":
                nota += 0.7 if jogador.idade >= 28 else -0.4

            idade_media = contexto_clube.get("idade_media_elenco")
            if isinstance(idade_media, (int, float)) and idade_media > 0:
                if jogador.idade <= idade_media - 2:
                    nota += 0.8
                elif jogador.idade >= idade_media + 4:
                    nota -= 0.4

        nacionalidade = jogador.nacionalidade.strip().lower()
        if not self.nacionalidades_preferenciais:
            nota += 1.5
        elif nacionalidade in self.nacionalidades_preferenciais:
            nota += 2.5
        else:
            nota -= 1.0

        if direcao == "entrada":
            salario_estimado = jogador.valor_mercado * 0.01
            if salario_estimado <= self.teto_salarial:
                nota += 1.5
            else:
                excesso_salario = salario_estimado - self.teto_salarial
                nota -= min(2.0, excesso_salario / max(self.teto_salarial, 1) * 2)

            if self.ticket_medio_transferencia and jogador.valor_mercado <= self.ticket_medio_transferencia * 1.25:
                nota += 0.8
            elif self.ticket_medio_transferencia and jogador.valor_mercado > self.ticket_medio_transferencia * 2:
                nota -= 0.8
        else:
            salario_estimado = jogador.valor_mercado * 0.01
            if salario_estimado >= self.teto_salarial * 0.75:
                nota += 0.6
            if jogador.idade >= 29:
                nota += 0.6
            elif jogador.idade <= 23:
                nota -= 0.3

        return max(0.0, min(10.0, round(nota, 1)))


PERFIS_SOCIAIS_CLUBE: dict[str, PerfilSocialClube] = {
    "real madrid": PerfilSocialClube(
        nome_clube="Real Madrid",
        teto_salarial=15_000_000,
        teto_valor_mercado=120_000_000,
        faixa_idade_preferida=(20, 29),
        historico_idade="equilibrado",
        ticket_medio_transferencia=60_000_000,
        nacionalidades_preferenciais={"brasil", "uruguai", "frança", "espanha", "inglaterra"},
    ),
    "barcelona": PerfilSocialClube(
        nome_clube="Barcelona",
        teto_salarial=14_000_000,
        teto_valor_mercado=110_000_000,
        faixa_idade_preferida=(18, 25),
        historico_idade="jovem",
        ticket_medio_transferencia=45_000_000,
        nacionalidades_preferenciais={"espanha", "brasil", "portugal", "frança", "uruguai"},
    ),
    "wolverhampton": PerfilSocialClube(
        nome_clube="Wolverhampton",
        teto_salarial=6_000_000,
        teto_valor_mercado=45_000_000,
        faixa_idade_preferida=(18, 26),
        historico_idade="jovem",
        ticket_medio_transferencia=20_000_000,
        nacionalidades_preferenciais={"portugal", "brasil", "espanha"},
    ),
    "burnley": PerfilSocialClube(
        nome_clube="Burnley",
        teto_salarial=3_000_000,
        teto_valor_mercado=18_000_000,
        faixa_idade_preferida=(19, 26),
        historico_idade="veterano",
        ticket_medio_transferencia=8_000_000,
        nacionalidades_preferenciais={"inglaterra", "irlanda", "escocia", "pais de gales"},
    ),
    "sporting": PerfilSocialClube(
        nome_clube="Sporting",
        teto_salarial=4_500_000,
        teto_valor_mercado=35_000_000,
        faixa_idade_preferida=(18, 24),
        historico_idade="jovem",
        ticket_medio_transferencia=18_000_000,
        nacionalidades_preferenciais={"portugal", "brasil", "argentina", "cabo verde"},
    ),
    "atletico mg": PerfilSocialClube(
        nome_clube="Atlético-MG",
        teto_salarial=5_000_000,
        teto_valor_mercado=28_000_000,
        faixa_idade_preferida=(24, 32),
        historico_idade="veterano",
        ticket_medio_transferencia=7_000_000,
        nacionalidades_preferenciais={"brasil", "argentina", "uruguai"},
    ),
}


def obter_perfil_clube(time_usuario: str) -> PerfilSocialClube:
    chave = _normalizar_nome_clube(time_usuario)
    if chave in PERFIS_SOCIAIS_CLUBE:
        return PERFIS_SOCIAIS_CLUBE[chave]

    return PerfilSocialClube(
        nome_clube=time_usuario.strip(),
        teto_salarial=5_000_000,
        teto_valor_mercado=30_000_000,
        faixa_idade_preferida=(18, 28),
        historico_idade="equilibrado",
        ticket_medio_transferencia=12_000_000,
        nacionalidades_preferenciais=set(),
    )


def _converter_para_jogador(item: Jogador | dict[str, Any]) -> Jogador:
    if isinstance(item, Jogador):
        return item
    return Jogador.from_dict(item)


def _avaliar_lista_rumores(
    time_usuario: str,
    lista_rumores: Iterable[Jogador | dict[str, Any]],
    contexto_clube: dict[str, Any] | None = None,
    direcao: str = "entrada",
) -> list[dict[str, Any]]:
    perfil = obter_perfil_clube(time_usuario)
    recomendacoes: list[dict[str, Any]] = []

    for rumor in lista_rumores:
        jogador = _converter_para_jogador(rumor)
        nota = perfil.combina_com(jogador, contexto_clube=contexto_clube, direcao=direcao)
        origem_destino = ""
        url_imagem = None
        url_perfil = None
        fonte = ""

        if isinstance(rumor, dict):
            origem_destino = str(rumor.get("origem_destino", ""))
            url_imagem = rumor.get("url_imagem")
            url_perfil = rumor.get("url_perfil")
            fonte = str(rumor.get("fonte", ""))

        recomendacoes.append(
            {
                "time_usuario": perfil.nome_clube,
                "jogador": jogador.to_dict(),
                "nota_realismo": nota,
                "direcao": direcao,
                "origem_destino": origem_destino,
                "impacto": str(rumor.get("impacto", "baixo")) if isinstance(rumor, dict) else "baixo",
                "url_imagem": url_imagem,
                "url_perfil": url_perfil,
                "fonte": fonte,
                "perfil_clube": {
                    "teto_salarial": perfil.teto_salarial,
                    "teto_valor_mercado": perfil.teto_valor_mercado,
                    "faixa_idade_preferida": perfil.faixa_idade_preferida,
                    "historico_idade": perfil.historico_idade,
                    "ticket_medio_transferencia": perfil.ticket_medio_transferencia,
                    "nacionalidades_preferenciais": sorted(perfil.nacionalidades_preferenciais),
                },
            }
        )

    recomendacoes.sort(key=lambda item: item["nota_realismo"], reverse=True)
    return recomendacoes


def recomendar_contratacoes(
    time_usuario: str,
    lista_rumores: Iterable[Jogador | dict[str, Any]],
    contexto_clube: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    return _avaliar_lista_rumores(time_usuario, lista_rumores, contexto_clube=contexto_clube, direcao="entrada")


def avaliar_rumores(time_usuario: str, rumores: dict[str, Any] | None = None) -> dict[str, Any]:
    dados_rumores = rumores if rumores is not None else buscar_rumores(time_usuario)
    chegadas = dados_rumores.get("chegadas", dados_rumores.get("entradas", [])) if isinstance(dados_rumores, dict) else []
    saidas = dados_rumores.get("saidas", []) if isinstance(dados_rumores, dict) else []
    contexto_clube = dados_rumores.get("contexto_clube", {}) if isinstance(dados_rumores, dict) else {}
    perfil = obter_perfil_clube(time_usuario)

    return {
        "time_usuario": perfil.nome_clube,
        "perfil_clube": {
            "nome_clube": perfil.nome_clube,
            "teto_salarial": perfil.teto_salarial,
            "teto_valor_mercado": perfil.teto_valor_mercado,
            "faixa_idade_preferida": perfil.faixa_idade_preferida,
            "historico_idade": perfil.historico_idade,
            "ticket_medio_transferencia": perfil.ticket_medio_transferencia,
            "nacionalidades_preferenciais": sorted(perfil.nacionalidades_preferenciais),
        },
        "contexto_clube": contexto_clube,
        "quantidade_chegadas": len(chegadas),
        "quantidade_saidas": len(saidas),
        "chegadas": _avaliar_lista_rumores(time_usuario, chegadas, contexto_clube=contexto_clube, direcao="entrada"),
        "saidas": _avaliar_lista_rumores(time_usuario, saidas, contexto_clube=contexto_clube, direcao="saida"),
    }


def exemplo_rumores() -> list[Jogador]:
    return [
        Jogador(
            nome="Joao Neves",
            idade=20,
            nacionalidade="Portugal",
            valor_mercado=55_000_000,
            clube_atual="Benfica",
            posicao="Meio-Campo",
            atributos_grafico={
                "Velocidade": 76,
                "Chute": 74,
                "Passe": 88,
                "Drible": 82,
                "Defesa": 70,
                "Físico": 73,
            },
        ),
        Jogador(
            nome="Victor Osimhen",
            idade=26,
            nacionalidade="Nigéria",
            valor_mercado=110_000_000,
            clube_atual="Napoli",
            posicao="Centroavante",
            atributos_grafico={
                "Velocidade": 90,
                "Chute": 91,
                "Passe": 70,
                "Drible": 78,
                "Defesa": 35,
                "Físico": 92,
            },
        ),
        Jogador(
            nome="Leny Yoro",
            idade=19,
            nacionalidade="França",
            valor_mercado=45_000_000,
            clube_atual="Lille",
            posicao="Zagueiro",
            atributos_grafico={
                "Velocidade": 78,
                "Chute": 40,
                "Passe": 68,
                "Drible": 62,
                "Defesa": 87,
                "Físico": 80,
            },
        ),
        Jogador(
            nome="Antony",
            idade=25,
            nacionalidade="Brasil",
            valor_mercado=35_000_000,
            clube_atual="Manchester United",
            posicao="Ponta Direita",
            atributos_grafico={
                "Velocidade": 84,
                "Chute": 76,
                "Passe": 74,
                "Drible": 86,
                "Defesa": 30,
                "Físico": 68,
            },
        ),
        Jogador(
            nome="Jamal Musiala",
            idade=22,
            nacionalidade="Alemanha",
            valor_mercado=140_000_000,
            clube_atual="Bayern Munich",
            posicao="Meia Atacante",
            atributos_grafico={
                "Velocidade": 87,
                "Chute": 84,
                "Passe": 85,
                "Drible": 94,
                "Defesa": 28,
                "Físico": 70,
            },
        ),
    ]


def exemplo_uso(time_usuario: str = "Wolverhampton") -> list[dict[str, Any]]:
    return recomendar_contratacoes(time_usuario, exemplo_rumores())