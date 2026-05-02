from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from scout_realista.busca import FonteIndisponivelError, TimeNaoEncontradoError, buscar_rumores, buscar_time
from scout_realista.mercado import avaliar_rumores, obter_perfil_clube


app = FastAPI(title="Scout Realista API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class JogadorResposta(BaseModel):
    id: str
    nome: str
    idade: int
    nacionalidade: str
    valor_mercado: float
    clube_atual: str
    posicao: str
    atributos_grafico: dict[str, int]


class RumorResposta(BaseModel):
    direcao: str
    nota_realismo: float
    jogador: JogadorResposta
    origem_destino: str = ""
    impacto: str = "baixo"
    url_imagem: str | None = None
    url_perfil: str | None = None
    fonte: str = ""


class DiscoveryResposta(BaseModel):
    id: str
    nome: str
    idade: int
    nacionalidade: str
    valor_mercado: float
    clube_atual: str
    posicao: str
    atributos_grafico: dict[str, int]
    url_imagem: str | None = None
    url_perfil: str | None = None
    direcao: str = "descoberta"
    origem_destino: str = ""
    impacto: str = "medio"
    fonte: str = "ScoutEngine"
    nota_realismo: float = 0.0


class TecnicoResposta(BaseModel):
    nome: str
    nacionalidade: str = ""
    estilo: str = ""


class TimeResposta(BaseModel):
    time: str
    tecnico: TecnicoResposta
    quantidade_jogadores: int = Field(ge=0)
    plantel: list[JogadorResposta]
    aviso_cache: str | None = None


class RumoresResposta(BaseModel):
    time_usuario: str
    perfil_clube: dict[str, Any]
    contexto_clube: dict[str, Any]
    quantidade_chegadas: int = Field(ge=0)
    quantidade_saidas: int = Field(ge=0)
    quantidade_descobertas: int = Field(ge=0)
    chegadas: list[RumorResposta]
    saidas: list[RumorResposta]
    descobertas: list[DiscoveryResposta]
    aviso_cache: str | None = None


_TECNIOS_POR_TIME = {
    "real madrid": {"nome": "Carlo Ancelotti", "nacionalidade": "Itália", "estilo": "Gestão experiente e posse vertical"},
    "barcelona": {"nome": "Hansi Flick", "nacionalidade": "Alemanha", "estilo": "Pressão alta e construção apoiada"},
    "wolverhampton": {"nome": "Gary O'Neil", "nacionalidade": "Inglaterra", "estilo": "Compacto e transição rápida"},
    "burnley": {"nome": "Scott Parker", "nacionalidade": "Inglaterra", "estilo": "Bloco organizado e intensidade"},
    "sporting": {"nome": "Rui Borges", "nacionalidade": "Portugal", "estilo": "Equilíbrio, pressão e circulação"},
}


def _normalizar_time(nome_time: str) -> str:
    return " ".join(nome_time.strip().lower().split())


def _obter_tecnico(nome_time: str) -> TecnicoResposta:
    tecnico = _TECNIOS_POR_TIME.get(_normalizar_time(nome_time))
    if tecnico is None:
        return TecnicoResposta(nome="Técnico não cadastrado", nacionalidade="", estilo="")
    return TecnicoResposta(**tecnico)


def _serializar_jogadores(jogadores: list[Any]) -> list[JogadorResposta]:
    return [JogadorResposta(**jogador.to_dict()) for jogador in jogadores]


def _serializar_rumor(item: dict[str, Any]) -> RumorResposta:
    return RumorResposta(
        direcao=item.get("direcao", "entrada"),
        nota_realismo=item.get("nota_realismo", 0.0),
        jogador=JogadorResposta(**item["jogador"]),
        origem_destino=item.get("origem_destino", ""),
        impacto=item.get("impacto", "baixo"),
        url_imagem=item.get("url_imagem"),
        url_perfil=item.get("url_perfil"),
        fonte=item.get("fonte", ""),
    )


def _serializar_descoberta(item: dict[str, Any]) -> DiscoveryResposta:
    return DiscoveryResposta(
        id=item["id"],
        nome=item["nome"],
        idade=item["idade"],
        nacionalidade=item["nacionalidade"],
        valor_mercado=item["valor_mercado"],
        clube_atual=item["clube_atual"],
        posicao=item["posicao"],
        atributos_grafico=item["atributos_grafico"],
        url_imagem=item.get("url_imagem"),
        url_perfil=item.get("url_perfil"),
        direcao=item.get("direcao", "descoberta"),
        origem_destino=item.get("origem_destino", ""),
        impacto=item.get("impacto", "medio"),
        fonte=item.get("fonte", "ScoutEngine"),
        nota_realismo=item.get("nota_realismo", 0.0),
    )


@app.get("/time/{nome_time}", response_model=TimeResposta)
def get_time(nome_time: str) -> TimeResposta:
    try:
        plantel = buscar_time(nome_time)
    except FonteIndisponivelError as error:
        raise HTTPException(status_code=503, detail={"mensagem": str(error), "time": nome_time}) from error
    except TimeNaoEncontradoError as error:
        raise HTTPException(status_code=503, detail={"mensagem": str(error), "time": nome_time}) from error
    if not plantel:
        raise HTTPException(status_code=503, detail={"mensagem": "Clube não encontrado na base de dados", "time": nome_time})

    aviso_cache = getattr(plantel, "aviso_cache", None)

    return TimeResposta(
        time=nome_time,
        tecnico=_obter_tecnico(nome_time),
        quantidade_jogadores=len(plantel),
        plantel=_serializar_jogadores(plantel),
        aviso_cache=aviso_cache,
    )


@app.get("/recomendacoes/{nome_time}", response_model=RumoresResposta)
def get_recomendacoes(nome_time: str) -> RumoresResposta:
    try:
        rumores_brutos = buscar_rumores(nome_time)
    except FonteIndisponivelError as error:
        raise HTTPException(status_code=503, detail={"mensagem": str(error), "time": nome_time}) from error
    except TimeNaoEncontradoError as error:
        raise HTTPException(status_code=503, detail={"mensagem": str(error), "time": nome_time}) from error
    recomendacoes = avaliar_rumores(nome_time, rumores_brutos)
    perfil = obter_perfil_clube(nome_time)

    return RumoresResposta(
        time_usuario=nome_time,
        perfil_clube={
            "nome_clube": perfil.nome_clube,
            "teto_salarial": perfil.teto_salarial,
            "teto_valor_mercado": perfil.teto_valor_mercado,
            "faixa_idade_preferida": perfil.faixa_idade_preferida,
            "historico_idade": perfil.historico_idade,
            "ticket_medio_transferencia": perfil.ticket_medio_transferencia,
            "nacionalidades_preferenciais": sorted(perfil.nacionalidades_preferenciais),
        },
        contexto_clube=recomendacoes.get("contexto_clube", {}),
        quantidade_chegadas=recomendacoes.get("quantidade_chegadas", 0),
        quantidade_saidas=recomendacoes.get("quantidade_saidas", 0),
        quantidade_descobertas=len(rumores_brutos.get("descobertas", [])),
        chegadas=[_serializar_rumor(item) for item in recomendacoes.get("chegadas", [])],
        saidas=[_serializar_rumor(item) for item in recomendacoes.get("saidas", [])],
        descobertas=[_serializar_descoberta(item) for item in rumores_brutos.get("descobertas", [])],
        aviso_cache=rumores_brutos.get("aviso_cache"),
    )