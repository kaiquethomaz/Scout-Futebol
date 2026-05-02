from __future__ import annotations

import argparse
from typing import Any

try:
    import plotly.graph_objects as go
except ImportError as error:  # pragma: no cover
    raise SystemExit("Dependência ausente: instale 'plotly' para executar o gráfico radar.") from error

try:
    from tabulate import tabulate
except ImportError:  # pragma: no cover
    tabulate = None

from scout_realista import Jogador, avaliar_rumores, buscar_rumores, buscar_time


ATRIBUTOS_RADAR = ("Velocidade", "Chute", "Passe", "Drible", "Defesa", "Físico")


def normalizar(texto: str) -> str:
    return " ".join(texto.strip().lower().replace("-", " ").split())


def encontrar_titular(elenco: list[Any], posicao_recomendada: str) -> Any:
    posicao_normalizada = normalizar(posicao_recomendada)

    for jogador in elenco:
        if normalizar(jogador.posicao) == posicao_normalizada:
            return jogador

    palavras_chave = set(posicao_normalizada.split())
    for jogador in elenco:
        posicao_jogador = normalizar(jogador.posicao)
        if palavras_chave.intersection(posicao_jogador.split()):
            return jogador

    return elenco[0] if elenco else None


def exibir_ranking(recomendacoes: list[dict[str, Any]], titulo: str) -> None:
    linhas = []
    for indice, item in enumerate(recomendacoes, start=1):
        jogador = item["jogador"]
        linhas.append(
            [
                indice,
                jogador["nome"],
                jogador["idade"],
                jogador["nacionalidade"],
                jogador["posicao"],
                f"€ {jogador['valor_mercado']:,.0f}".replace(",", "."),
                item["nota_realismo"],
            ]
        )

    cabecalho = ["#", "Nome", "Idade", "Nacionalidade", "Posição", "Valor de Mercado", "Nota de Realismo"]

    print(f"\n{titulo}")
    print("-" * 80)
    if tabulate is not None:
        print(tabulate(linhas, headers=cabecalho, tablefmt="github", stralign="left", numalign="right"))
    else:
        print(" | ".join(cabecalho))
        for linha in linhas:
            print(" | ".join(str(campo) for campo in linha))


def gerar_grafico_radar(jogador_recomendado: Any, jogador_titular: Any, time_usuario: str) -> None:
    valores_recomendado = [jogador_recomendado.atributos_grafico.get(atributo, 0) for atributo in ATRIBUTOS_RADAR]
    valores_titular = [jogador_titular.atributos_grafico.get(atributo, 0) for atributo in ATRIBUTOS_RADAR]

    categorias = list(ATRIBUTOS_RADAR) + [ATRIBUTOS_RADAR[0]]
    valores_recomendado = valores_recomendado + [valores_recomendado[0]]
    valores_titular = valores_titular + [valores_titular[0]]

    figura = go.Figure()
    figura.add_trace(
        go.Scatterpolar(
            r=valores_recomendado,
            theta=categorias,
            fill="toself",
            name=f"Recomendado: {jogador_recomendado.nome}",
        )
    )
    figura.add_trace(
        go.Scatterpolar(
            r=valores_titular,
            theta=categorias,
            fill="toself",
            name=f"Titular: {jogador_titular.nome}",
        )
    )

    figura.update_layout(
        title=f"Radar Comparativo - {time_usuario}",
        polar=dict(
            radialaxis=dict(visible=True, range=[0, 100]),
        ),
        showlegend=True,
        template="plotly_white",
    )

    figura.show()


def main(time_usuario: str = "Real Madrid") -> None:
    elenco = buscar_time(time_usuario)
    rumores = buscar_rumores(time_usuario)
    recomendacoes = avaliar_rumores(time_usuario, rumores)

    exibir_ranking(recomendacoes["chegadas"], "POSSÍVEIS CHEGADAS")
    exibir_ranking(recomendacoes["saidas"], "POSSÍVEIS SAÍDAS")

    if not recomendacoes["chegadas"]:
        print("\nNenhuma chegada encontrada para comparar no radar.")
        return

    jogador_recomendado_obj = Jogador.from_dict(recomendacoes["chegadas"][0]["jogador"])
    jogador_titular = encontrar_titular(elenco, jogador_recomendado_obj.posicao)

    if jogador_titular is None:
        print("\nNenhum jogador no elenco foi encontrado para comparação no radar.")
        return

    print(
        f"\nComparação de radar: {jogador_recomendado_obj.nome} x {jogador_titular.nome}"
    )
    gerar_grafico_radar(jogador_recomendado_obj, jogador_titular, time_usuario)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scout Realista - ranking e radar comparativo")
    parser.add_argument("--time", default="Real Madrid", help="Nome do time para análise")
    argumentos = parser.parse_args()
    main(argumentos.time)