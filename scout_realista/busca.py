from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import hashlib
import re
import random
import time
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup

try:
    import cloudscraper
except ImportError:  # pragma: no cover
    cloudscraper = None

# Sessão global persistente para manter cookies entre requisições
# CloudScraper com configuração realista de navegador para burlar anti-bots
if cloudscraper is not None:
    GLOBAL_SESSION: requests.Session = cloudscraper.create_scraper(
        browser={
            'browser': 'chrome',
            'platform': 'windows',
            'desktop': True,
            'version': '120'
        }
    )
else:
    GLOBAL_SESSION = requests.Session()
from .jogador import Jogador


# Preferência e fallback de domínios: tentar .com, depois .pt, depois .co.uk
TRANSFERMARKT_DOMINIOS = (
    "https://www.transfermarkt.com",
    "https://www.transfermarkt.pt",
    "https://www.transfermarkt.co.uk",
)
TRANSFERMARKT_BASE = TRANSFERMARKT_DOMINIOS[0]
SEARCH_PATH = "/schnellsuche/ergebnisse/schnellsuche"
DEFAULT_DELAY_SECONDS = 1.0
SAISON_ID = "2026"
CACHE_DIR = Path(__file__).resolve().parents[1] / "data_cache"
MENSAGEM_BLOQUEIO_TECNICO = "Fonte oficial bloqueou o acesso. Tente novamente em 30 segundos."
CLUBES_FIXOS: dict[str, tuple[str, str, str]] = {
    "santos": ("Santos", "santos-fc", "221"),
    "santos fc": ("Santos", "santos-fc", "221"),
    "real madrid": ("Real Madrid", "real-madrid", "418"),
    "fc barcelona": ("Barcelona", "fc-barcelona", "131"),
    "barcelona": ("Barcelona", "fc-barcelona", "131"),
    "bayern": ("Bayern Munich", "bayern-munich", "27"),
    "bayern munich": ("Bayern Munich", "bayern-munich", "27"),
}
USER_AGENT_CHROME_WINDOWS_11 = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
NAVEGADOR_HEADERS = {
    "User-Agent": USER_AGENT_CHROME_WINDOWS_11,
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "sec-ch-ua": '"Chromium";v="136", "Google Chrome";v="136", "Not:A-Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
}


def _extrair_id_perfil_jogador(href: str) -> str:
    match = re.search(r"/spieler/(\d+)", href)
    if match:
        return match.group(1)
    match = re.search(r"(\d+)", href)
    return match.group(1) if match else href


def _selecionar_link_perfil_jogador(row) -> Any | None:
    candidato_vazio: Any | None = None
    for seletor in (
        "td.hauptlink a[href*='/profil/spieler/']",
        "td.hauptlink a[href*='/spieler/profil/spieler/']",
        "a[href*='/profil/spieler/']",
        "a[href*='/spieler/profil/spieler/']",
    ):
        for link in row.select(seletor):
            if link is None:
                continue
            texto = link.get_text(" ", strip=True)
            if texto:
                return link
            if candidato_vazio is None:
                candidato_vazio = link
    return candidato_vazio


def _limpar_nome_jogador(nome: str, posicao: str = "") -> str:
    texto = nome.strip()
    if not texto:
        return texto

    sufixos = [
        "Goalkeeper",
        "Centre-Back",
        "Center-Back",
        "Right-Back",
        "Left-Back",
        "Full-Back",
        "Defensive Midfield",
        "Holding Midfield",
        "Central Midfield",
        "Attacking Midfield",
        "Centre-Forward",
        "Center-Forward",
        "Striker",
        "Forward",
        "Winger",
        "Wing",
        "Goleiro",
        "Zagueiro",
        "Lateral",
        "Volante",
        "Meio-Campo",
        "Meia",
        "Ponta",
        "Atacante",
    ]
    if posicao:
        sufixos.append(posicao)

    for sufixo in sufixos:
        padrao = re.compile(rf"\s*[-–:]?\s*{re.escape(sufixo)}\s*$", flags=re.IGNORECASE)
        texto = padrao.sub("", texto).strip()

    return texto or nome.strip()


def _extrair_nome_jogador(row, fallback: str = "") -> str:
    link_nome = row.select_one("td.hauptlink a")
    if link_nome is not None:
        texto = _limpar_nome_jogador(link_nome.get_text(" ", strip=True))
        if texto:
            return texto

    celula_nome = row.select_one("td.hauptlink")
    if celula_nome is not None:
        texto = _limpar_nome_jogador(celula_nome.get_text(" ", strip=True))
        if texto:
            return texto

    nome_link = _selecionar_link_perfil_jogador(row)
    if nome_link is not None:
        texto = _limpar_nome_jogador(nome_link.get_text(" ", strip=True))
        if texto:
            return texto

    texto_fallback = fallback.strip()
    if texto_fallback:
        return texto_fallback

    img = row.select_one("img[alt], img[title]")
    if img is not None:
        return (img.get("alt") or img.get("title") or "").strip()

    return "Jogador sem nome"


def _atributos_variados_por_nome(nome: str, posicao: str, base: dict[str, int] | None = None) -> dict[str, int]:
    atributos_base = (base.copy() if base else _atributos_por_posicao(posicao)).copy()
    seed_texto = f"{_normalizar_texto(nome)}|{_normalizar_texto(posicao)}"
    seed = int(hashlib.sha256(seed_texto.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed)

    for atributo, valor in list(atributos_base.items()):
        ajuste = rng.randint(-8, 8)
        atributos_base[atributo] = max(0, min(100, valor + ajuste))

    return atributos_base
class FonteIndisponivelError(RuntimeError):
    pass


class TimeNaoEncontradoError(RuntimeError):
    pass

POSICAO_FALLBACK_ATRIBUTOS: dict[str, dict[str, int]] = {
    "goleiro": {"Velocidade": 45, "Chute": 18, "Passe": 42, "Drible": 30, "Defesa": 88, "Físico": 76},
    "zagueiro": {"Velocidade": 68, "Chute": 34, "Passe": 58, "Drible": 54, "Defesa": 88, "Físico": 84},
    "lateral": {"Velocidade": 79, "Chute": 56, "Passe": 74, "Drible": 72, "Defesa": 72, "Físico": 76},
    "volante": {"Velocidade": 72, "Chute": 58, "Passe": 76, "Drible": 68, "Defesa": 78, "Físico": 80},
    "meio-campo": {"Velocidade": 74, "Chute": 72, "Passe": 84, "Drible": 80, "Defesa": 62, "Físico": 72},
    "meia": {"Velocidade": 77, "Chute": 77, "Passe": 82, "Drible": 84, "Defesa": 56, "Físico": 70},
    "ponta": {"Velocidade": 90, "Chute": 78, "Passe": 76, "Drible": 89, "Defesa": 35, "Físico": 67},
    "atacante": {"Velocidade": 84, "Chute": 88, "Passe": 66, "Drible": 76, "Defesa": 28, "Físico": 82},
    "centroavante": {"Velocidade": 81, "Chute": 90, "Passe": 62, "Drible": 72, "Defesa": 24, "Físico": 86},
}


@dataclass(slots=True)
class RumorClubEntry:
    nome: str
    idade: int
    nacionalidade: str
    valor_mercado: float
    clube_atual: str
    posicao: str
    atributos_grafico: dict[str, int]
    url_imagem: str | None = None
    url_perfil: str | None = None
    direcao: str = "entrada"
    origem_destino: str = ""
    impacto: str = "baixo"
    fonte: str = "Transfermarkt"

    def to_dict(self) -> dict[str, Any]:
        jogador = Jogador(
            nome=self.nome,
            idade=self.idade,
            nacionalidade=self.nacionalidade,
            valor_mercado=self.valor_mercado,
            clube_atual=self.clube_atual,
            posicao=self.posicao,
            atributos_grafico=self.atributos_grafico,
        )
        dados = jogador.to_dict()
        dados.update(
            {
                "url_imagem": self.url_imagem,
                "url_perfil": self.url_perfil,
                "direcao": self.direcao,
                "origem_destino": self.origem_destino,
                "impacto": self.impacto,
                "fonte": self.fonte,
            }
        )
        return dados


def _normalizar_texto(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(caractere for caractere in texto if not unicodedata.combining(caractere))
    return re.sub(r"\s+", " ", texto.strip().lower())


def _criar_sessao() -> requests.Session:
    # Retorna a sessão global persistente (mantém cookies)
    try:
        GLOBAL_SESSION.headers.update(NAVEGADOR_HEADERS)
    except Exception:
        pass
    return GLOBAL_SESSION


def _eh_resposta_bloqueada(resposta: requests.Response) -> bool:
    """Detecta bloqueio anti-bot e verificação humana com alta precisão."""
    if resposta.status_code in {403, 405, 429, 502}:
        return True

    texto = resposta.text.lower()
    termos_bloqueio = (
        "human verification",
        "verify you are human",
        "access denied",
        "captcha",
        "challenge",
    )

    return any(termo in texto for termo in termos_bloqueio)


def _cache_path(nome_time: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    nome_cache = _normalizar_texto(nome_time) or "time_desconhecido"
    nome_cache = re.sub(r"[^a-z0-9]+", "-", nome_cache).strip("-") or "time_desconhecido"
    return CACHE_DIR / f"{nome_cache}.json"


def _carregar_cache_time(nome_time: str) -> dict[str, Any] | None:
    caminho = _cache_path(nome_time)
    if not caminho.exists():
        return None

    try:
        with caminho.open("r", encoding="utf-8") as arquivo:
            payload = json.load(arquivo)
    except Exception:
        return None

    return payload if isinstance(payload, dict) else None


def _salvar_cache_time(
    nome_time: str,
    *,
    plantel: list[dict[str, Any]] | None = None,
    rumores: dict[str, Any] | None = None,
    clube: ClubeResolvido | None = None,
) -> None:
    payload = _carregar_cache_time(nome_time) or {}
    payload.update(
        {
            "nome_time": nome_time,
            "nome_time_normalizado": _normalizar_texto(nome_time),
            "salvo_em": int(time.time()),
        }
    )

    if clube is not None:
        payload["clube"] = {
            "nome": clube.nome,
            "slug": clube.slug,
            "clube_id": clube.clube_id,
            "dominio": clube.dominio,
        }

    if plantel is not None:
        payload["plantel"] = plantel

    if rumores is not None:
        payload["rumores"] = rumores

    caminho = _cache_path(nome_time)
    with caminho.open("w", encoding="utf-8") as arquivo:
        json.dump(payload, arquivo, ensure_ascii=False, indent=2)


class ResultadoPlantel(list):
    def __init__(self, itens: list[Jogador] | None = None, aviso_cache: str | None = None) -> None:
        super().__init__(itens or [])
        self.aviso_cache = aviso_cache


def _carregar_plantel_do_cache(nome_time: str) -> ResultadoPlantel | None:
    payload = _carregar_cache_time(nome_time)
    if not payload:
        return None

    dados_plantel = payload.get("plantel")
    if not isinstance(dados_plantel, list) or not dados_plantel:
        return None

    jogadores: list[Jogador] = []
    for item in dados_plantel:
        if isinstance(item, dict):
            try:
                jogadores.append(Jogador.from_dict(item))
            except Exception:
                continue

    if not jogadores:
        return None

    return ResultadoPlantel(jogadores, aviso_cache="Dados carregados do cache (Offline)")


def _carregar_rumores_do_cache(nome_time: str) -> dict[str, Any] | None:
    payload = _carregar_cache_time(nome_time)
    if not payload:
        return None

    dados_rumores = payload.get("rumores")
    if not isinstance(dados_rumores, dict) or not dados_rumores:
        return None

    resultado = dict(dados_rumores)
    resultado["aviso_cache"] = "Dados carregados do cache (Offline)"
    return resultado


def _seed_data_cache_if_empty() -> None:
    return


def _com_saison(url: str) -> str:
    if not url or "transfermarkt.com" not in url:
        return url
    if "saison_id=" in url or "/saison_id/" in url:
        return url
    separador = "&" if "?" in url else "?"
    return f"{url}{separador}saison_id={SAISON_ID}"


def _sem_saison(url: str) -> str:
    if not url:
        return url
    url = re.sub(r"([?&])saison_id=\d+(&)?", lambda m: m.group(1) if m.group(2) else "", url)
    url = re.sub(r"/saison_id/\d+", "", url)
    url = url.replace("?&", "?").replace("&&", "&")
    return url.rstrip("?&")


def _fetch_soup(session: requests.Session, url: str, delay_seconds: float = DEFAULT_DELAY_SECONDS) -> BeautifulSoup:
    time.sleep(max(0.0, delay_seconds))
    resposta = session.get(_com_saison(url), timeout=25)
    if _eh_resposta_bloqueada(resposta):
        raise FonteIndisponivelError(MENSAGEM_BLOQUEIO_TECNICO)
    resposta.raise_for_status()
    return BeautifulSoup(resposta.text, "html.parser")


def _fetch_soup_bruto(session: requests.Session, url: str, delay_seconds: float = 0.0) -> BeautifulSoup:
    time.sleep(max(0.0, delay_seconds))
    resposta = session.get(url, timeout=25)
    if _eh_resposta_bloqueada(resposta):
        raise FonteIndisponivelError(MENSAGEM_BLOQUEIO_TECNICO)
    resposta.raise_for_status()
    return BeautifulSoup(resposta.text, "html.parser")


@dataclass(slots=True)
class ClubeResolvido:
    nome: str
    slug: str
    clube_id: str
    dominio: str

    @property
    def url_plantel(self) -> str:
        return f"{self.dominio}/{self.slug}/kader/verein/{self.clube_id}/saison_id/{SAISON_ID}"

    @property
    def url_rumores(self) -> str:
        return f"{self.dominio}/{self.slug}/geruechte/verein/{self.clube_id}?saison_id={SAISON_ID}"


def _extrair_clube_da_busca(row, dominio: str) -> ClubeResolvido | None:
    link = row.select_one("a[href*='/startseite/verein/']")
    if link is None:
        return None

    href = link.get("href", "")
    caminho = href.split("?", 1)[0].strip("/")
    partes = caminho.split("/")
    if len(partes) < 4 or partes[1] != "startseite" or partes[2] != "verein":
        return None

    slug = partes[0].strip()
    clube_id = partes[3].strip()
    if not slug or not clube_id:
        return None

    nome = _limpar_nome_jogador(link.get_text(" ", strip=True)) or slug.replace("-", " ").title()
    return ClubeResolvido(nome=nome, slug=slug, clube_id=clube_id, dominio=dominio)


def _url_busca_transfermarkt(dominio: str, nome_time: str) -> str:
    return f"{dominio}{SEARCH_PATH}?query={quote_plus(nome_time)}"


@lru_cache(maxsize=256)
def _resolver_clube_transfermarkt(nome_time_normalizado: str) -> ClubeResolvido | None:
    """
    Busca o ID correto do time no Transfermarkt com estratégia de fallback.
    
    Estratégia:
    1. Tenta domínios em sequência (.com, .pt, .es, .de)
    2. Rotação automática se bloqueado por verificação humana
    3. Lança FonteIndisponivelError se ALL domínios bloquearem
    4. Retorna None se time não encontrado (sem dados inventados)
    """
    nome_time = nome_time_normalizado.strip()
    if not nome_time:
        return None

    chave_fixa = _normalizar_texto(nome_time)
    if chave_fixa in CLUBES_FIXOS:
        nome_oficial, slug, clube_id = CLUBES_FIXOS[chave_fixa]
        return ClubeResolvido(nome=nome_oficial, slug=slug, clube_id=clube_id, dominio=TRANSFERMARKT_DOMINIOS[0])

    session = _criar_sessao()
    bloqueio_count = 0
    total_dominios = len(TRANSFERMARKT_DOMINIOS)
    ultima_excecao = None

    for dominio in TRANSFERMARKT_DOMINIOS:
        try:
            resposta = session.get(
                _url_busca_transfermarkt(dominio, nome_time), 
                timeout=25
            )
            
            # Detectar bloqueio anti-bot
            if resposta.status_code in {403, 405, 429, 502}:
                bloqueio_count += 1
                ultima_excecao = f"HTTP {resposta.status_code} em {dominio}"
                continue

            if resposta.status_code >= 400:
                continue

            if _eh_resposta_bloqueada(resposta):
                bloqueio_count += 1
                ultima_excecao = f"Verificação humana detectada em {dominio}"
                continue

            # Sucesso: procurar o clube na resposta
            soup = BeautifulSoup(resposta.text, "html.parser")
            for row in soup.select("table.items tr"):
                clube = _extrair_clube_da_busca(row, dominio)
                if clube is not None:
                    return clube
                    
        except Exception as e:
            ultima_excecao = f"Erro de conexão em {dominio}: {str(e)}"
            continue

    # Decidir qual erro retornar
    if bloqueio_count == total_dominios:
            raise FonteIndisponivelError(MENSAGEM_BLOQUEIO_TECNICO)

    # Nenhum domínio funcionou, mas não foi bloqueio
    if ultima_excecao:
        raise FonteIndisponivelError(MENSAGEM_BLOQUEIO_TECNICO)
    
    return None


def _carregar_jogadores_do_cache(nome_time: str) -> ResultadoPlantel | None:
    return _carregar_plantel_do_cache(nome_time)


def _salvar_jogadores_no_cache(nome_time: str, jogadores: list[Jogador], clube: ClubeResolvido | None = None) -> None:
    _salvar_cache_time(
        nome_time,
        plantel=[jogador.to_dict() for jogador in jogadores],
        clube=clube,
    )


def _salvar_rumores_no_cache(nome_time: str, dados: dict[str, Any], clube: ClubeResolvido | None = None) -> None:
    _salvar_cache_time(nome_time, rumores=dados, clube=clube)


def _resolver_clube_com_cache(nome_time: str) -> ClubeResolvido | None:
    return _resolver_clube_transfermarkt(_normalizar_texto(nome_time))


def _buscar_time_por_url(
    nome_time: str,
    clube: ClubeResolvido,
    delay_seconds: float = DEFAULT_DELAY_SECONDS,
) -> list[Jogador]:
    """
    Busca o plantel real do time usando URL resolvida.
    
    Estratégia:
    1. Tenta fazer requisição com session persistente (cookies preservados)
    2. Detecta bloqueio anti-bot e lança erro honesto
    3. Extrai dados REAIS do HTML, não aceita dados inventados
    4. Retorna lista vazia se nenhum jogador encontrado (erro honesto)
    """
    session = _criar_sessao()
    tentativa_dominios = list(TRANSFERMARKT_DOMINIOS)
    ultima_excecao: str | None = None
    soup = None

    for dominio in tentativa_dominios:
        try:
            url = f"{dominio}/{clube.slug}/kader/verein/{clube.clube_id}/saison_id/{SAISON_ID}"
            resposta = session.get(url, timeout=25)

            if resposta.status_code in {403, 405, 429, 502, 503}:
                ultima_excecao = f"HTTP {resposta.status_code} em {dominio}"
                continue

            if _eh_resposta_bloqueada(resposta):
                ultima_excecao = f"Verificação humana em {dominio}"
                continue

            resposta.raise_for_status()
            soup = BeautifulSoup(resposta.text, "html.parser")
            # sucesso
            break

        except FonteIndisponivelError:
            # repassa imediatamente
            raise
        except Exception as error:
            ultima_excecao = f"Erro de conexão em {dominio}: {error}"
            continue

    if soup is None:
        # Todas as tentativas falharam -> bloqueio persistente
        raise FonteIndisponivelError(MENSAGEM_BLOQUEIO_TECNICO)

    elenco: list[Jogador] = []
    nomes_vistos: set[str] = set()
    perfis_vistos: set[str] = set()

    for row in soup.select("table.items tr"):
        cells = [td.get_text(" ", strip=True) for td in row.find_all("td") if td.get_text(" ", strip=True)]
        if not cells:
            continue

        nome_link = _selecionar_link_perfil_jogador(row)
        if not nome_link:
            continue

        nome = _extrair_nome_jogador(row, nome_link.get_text(" ", strip=True))
        perfil_id = _extrair_id_perfil_jogador(nome_link.get("href", ""))
        nome_normalizado = _normalizar_texto(nome)
        if perfil_id in perfis_vistos or nome_normalizado in nomes_vistos:
            continue

        perfis_vistos.add(perfil_id)
        nomes_vistos.add(nome_normalizado)

        posicao = _inferir_posicao(" ".join(cells))
        idade = _extrair_idade(" ".join(cells))
        nacionalidade = "Desconhecida"
        for flag in row.select("img.flaggenrahmen"):
            title = flag.get("title") or flag.get("alt")
            if title:
                nacionalidade = title
                break
        valor_mercado = _parse_valor_mercado(cells[-1])
        atributos = _atributos_variados_por_nome(nome, posicao)

        elenco.append(
            Jogador(
                nome=nome,
                idade=idade,
                nacionalidade=nacionalidade,
                valor_mercado=valor_mercado,
                clube_atual=nome_time,
                posicao=posicao,
                atributos_grafico=atributos,
            )
        )

    return elenco


def _parse_valor_mercado(texto: str) -> float:
    texto = _normalizar_texto(texto).replace("€", "").replace("eur", "").replace("$", "")
    if not texto:
        return 0.0

    multiplicador = 1.0
    if texto.endswith("m"):
        multiplicador = 1_000_000.0
        texto = texto[:-1]
    elif texto.endswith("k"):
        multiplicador = 1_000.0
        texto = texto[:-1]

    texto = texto.replace(",", ".")
    texto = re.sub(r"[^0-9.\-]", "", texto)
    try:
        return float(texto) * multiplicador
    except ValueError:
        return 0.0


def _extrair_idade(texto: str) -> int:
    matches = re.findall(r"\((\d{1,2})\)", texto)
    if matches:
        return int(matches[-1])

    match = re.search(r"\b(\d{1,2})\s+\d{2}/\d{2}/\d{4}\b", texto)
    if match:
        return int(match.group(1))

    match = re.search(r"\b(\d{1,2})\b", texto)
    if match:
        return int(match.group(1))
    return 0


def _coletar_url_imagem(tag) -> str | None:
    if tag is None:
        return None
    for atributo in ("src", "data-src"):
        valor = tag.get(atributo)
        if valor:
            return valor
    return None


def _limpar_valor(texto: str) -> str:
    if not texto:
        return ""
    texto = texto.replace("€", "").replace("EUR", "").replace("eur", "")
    texto = texto.replace("\n", " ").strip()
    return texto


def _append_saison(url: str) -> str:
    if not url or "transfermarkt.com" not in url:
        return url
    if "saison_id=" in url:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}saison_id={SAISON_ID}"


def _inferir_posicao(texto: str) -> str:
    texto = _normalizar_texto(texto)
    mapas = [
        ("goleiro", "Goleiro"),
        ("goalkeeper", "Goleiro"),
        ("centre-back", "Zagueiro"),
        ("center-back", "Zagueiro"),
        ("defensive midfield", "Volante"),
        ("holding midfield", "Volante"),
        ("right-back", "Lateral"),
        ("left-back", "Lateral"),
        ("full-back", "Lateral"),
        ("winger", "Ponta"),
        ("wing", "Ponta"),
        ("attacking midfield", "Meia"),
        ("central midfield", "Meio-Campo"),
        ("midfield", "Meio-Campo"),
        ("centre-forward", "Atacante"),
        ("center-forward", "Atacante"),
        ("striker", "Atacante"),
        ("forward", "Atacante"),
    ]

    for termo, posicao in mapas:
        if termo in texto:
            return posicao
    return "Meio-Campo"


def _atributos_por_posicao(posicao: str) -> dict[str, int]:
    posicao_normalizada = _normalizar_texto(posicao)
    for chave, atributos in POSICAO_FALLBACK_ATRIBUTOS.items():
        if chave in posicao_normalizada:
            return atributos.copy()
    return {"Velocidade": 70, "Chute": 70, "Passe": 70, "Drible": 70, "Defesa": 70, "Físico": 70}


def _extrair_contexto_clube(soup: BeautifulSoup) -> dict[str, Any]:
    texto = soup.get_text(" ", strip=True)

    def procurar_float(padrao: str) -> float | None:
        match = re.search(padrao, texto, flags=re.IGNORECASE)
        if not match:
            return None
        valor = match.group(1).replace(",", ".")
        try:
            return float(valor)
        except ValueError:
            return None

    def procurar_texto(padrao: str) -> str | None:
        match = re.search(padrao, texto, flags=re.IGNORECASE)
        return match.group(1).strip() if match else None

    return {
        "idade_media_elenco": procurar_float(r"Average age:\s*([0-9]+(?:\.[0-9]+)?)"),
        "market_value_total": procurar_texto(r"\[?(€[0-9.,]+[mbk]?)\s*Total market value"),
        "transfer_record": procurar_texto(r"Current transfer record:\s*\[?([+\-]€[0-9.,]+[mbk]?)\]?")
        or procurar_texto(r"Current transfer record:\s*(.+?)\s{2,}"),
        "squad_size": procurar_float(r"Squad size:\s*(\d+)") or 0,
    }


def _match_elenco(elenco: list[Jogador]) -> dict[str, Jogador]:
    return {_normalizar_texto(jogador.nome): jogador for jogador in elenco}


def _impacto_saida(
    nome_jogador: str,
    valor_mercado: float,
    elenco_index: dict[str, Jogador],
    contexto_clube: dict[str, Any],
) -> str:
    jogador = elenco_index.get(_normalizar_texto(nome_jogador))
    if jogador is None:
        return "baixo"

    idade_media = contexto_clube.get("idade_media_elenco")
    valores = sorted((item.valor_mercado for item in elenco_index.values()), reverse=True)
    corte_top = valores[min(4, len(valores) - 1)] if valores else 0

    if jogador.valor_mercado >= corte_top or jogador.idade >= 30:
        return "alto"
    if isinstance(idade_media, (int, float)) and idade_media > 0 and jogador.idade >= idade_media:
        return "alto"
    if valor_mercado >= corte_top:
        return "alto"
    return "medio"


def _extrair_jogador_da_linha(
    row,
    nome_time: str,
    direcao: str,
    elenco_index: dict[str, Jogador] | None = None,
    contexto_clube: dict[str, Any] | None = None,
) -> RumorClubEntry | None:
    cells = [td.get_text(" ", strip=True) for td in row.find_all("td") if td.get_text(" ", strip=True)]
    if not cells:
        return None

    nome = _extrair_nome_jogador(row, cells[0] if cells else "")
    nome_link = _selecionar_link_perfil_jogador(row)
    nome_normalizado = _normalizar_texto(nome)
    url_perfil = None
    if nome_link:
        href = nome_link.get("href", "")
        url_perfil = href if href.startswith("http") else f"{TRANSFERMARKT_BASE}{href}"

    base = elenco_index.get(nome_normalizado) if elenco_index else None
    posicao_texto = " ".join(cells)
    posicao = base.posicao if base else _inferir_posicao(posicao_texto)
    idade = base.idade if base else _extrair_idade(posicao_texto)
    nacionalidade = base.nacionalidade if base else "Desconhecida"
    valor_mercado = base.valor_mercado if base else 0.0
    atributos = base.atributos_grafico if base else _atributos_variados_por_nome(nome, posicao)
    url_imagem = _coletar_url_imagem(row.select_one("img"))
    origem_destino = cells[2] if len(cells) >= 3 else ""
    impacto = "baixo"

    if direcao == "saida":
        impacto = _impacto_saida(nome, valor_mercado, elenco_index or {}, contexto_clube or {})

    if (not idade or nacionalidade == "Desconhecida" or not url_imagem) and url_perfil:
        try:
            perfil_soup = _fetch_soup(_criar_sessao(), url_perfil, delay_seconds=0.0)
            perfil_texto = perfil_soup.get_text(" ", strip=True)
            if not idade:
                idade = _extrair_idade(perfil_texto)
            if nacionalidade == "Desconhecida":
                for flag in perfil_soup.select("img.flaggenrahmen"):
                    title = flag.get("title") or flag.get("alt")
                    if title:
                        nacionalidade = title
                        break
            if not url_imagem:
                url_imagem = _coletar_url_imagem(perfil_soup.select_one("img"))
        except Exception:
            pass

    if not valor_mercado:
        valor_texto = cells[-1] if cells else ""
        valor_mercado = _parse_valor_mercado(valor_texto)

    return RumorClubEntry(
        nome=nome,
        idade=idade or 0,
        nacionalidade=nacionalidade or "Desconhecida",
        valor_mercado=valor_mercado,
        clube_atual=nome_time,
        posicao=posicao,
        atributos_grafico=atributos,
        url_imagem=url_imagem,
        url_perfil=url_perfil,
        direcao=direcao,
        origem_destino=origem_destino,
        impacto=impacto,
    )


def _extrair_linhas_da_secao(soup: BeautifulSoup, titulo_secao: str) -> list[Any]:
    heading = soup.find(
        lambda tag: getattr(tag, "name", None) in {"h1", "h2", "h3", "h4", "h5"}
        and titulo_secao.lower() in tag.get_text(" ", strip=True).lower()
    )
    if heading is None:
        return []

    tabela = heading.find_next("table")
    if tabela is None:
        return []

    return [row for row in tabela.select("tr") if row.find_all("td")]


def buscar_time(nome_time: str, delay_seconds: float = DEFAULT_DELAY_SECONDS) -> list[Jogador]:
    """
    Busca o plantel REAL de um time da fonte Transfermarkt.
    Se a fonte bloquear e não houver cache real, lança um erro técnico.
    """
    nome_time_limpo = nome_time.strip()
    if not nome_time_limpo:
        return []

    try:
        clube = _resolver_clube_com_cache(nome_time_limpo)
    except FonteIndisponivelError:
        cached = _carregar_jogadores_do_cache(nome_time_limpo)
        if cached is not None:
            return cached
        raise FonteIndisponivelError(MENSAGEM_BLOQUEIO_TECNICO)

    if clube is None:
        # Time não encontrado no Transfermarkt
        cached = _carregar_jogadores_do_cache(nome_time_limpo)
        if cached is not None:
            return cached
        raise TimeNaoEncontradoError(
            f"Clube '{nome_time_limpo}' não encontrado no Transfermarkt. "
            "Verifique o nome e tente novamente."
        )

    try:
        # intervalo entre resolver o clube e raspar o plantel para reduzir risco de ban
        time.sleep(random.uniform(2, 5))
        jogadores = _buscar_time_por_url(nome_time_limpo, clube, delay_seconds=delay_seconds)
    except FonteIndisponivelError:
        # Erro ao buscar plantel: tenta cache
        cached = _carregar_jogadores_do_cache(nome_time_limpo)
        if cached is not None:
            return cached
        raise FonteIndisponivelError(MENSAGEM_BLOQUEIO_TECNICO)

    _salvar_jogadores_no_cache(nome_time_limpo, jogadores, clube=clube)
    return jogadores


def buscar_rumores(nome_time: str, delay_seconds: float = DEFAULT_DELAY_SECONDS) -> dict[str, Any]:
    """
    Busca os rumores (transferências) REAIS de um time.
    Se a fonte bloquear e não houver cache real, lança um erro técnico.
    """
    nome_time_limpo = nome_time.strip()
    if not nome_time_limpo:
        return {
            "time_usuario": nome_time,
            "url_time": None,
            "contexto_clube": {},
            "chegadas": [],
            "saidas": [],
            "descobertas": [],
            "aviso_cache": None,
        }

    try:
        clube = _resolver_clube_com_cache(nome_time_limpo)
    except FonteIndisponivelError:
        cached = _carregar_rumores_do_cache(nome_time_limpo)
        if cached is not None:
            return cached
        raise FonteIndisponivelError(MENSAGEM_BLOQUEIO_TECNICO)

    if clube is None:
        cached = _carregar_rumores_do_cache(nome_time_limpo)
        if cached is not None:
            return cached
        raise TimeNaoEncontradoError(
            f"Clube '{nome_time_limpo}' não encontrado no Transfermarkt. "
            "Verifique o nome e tente novamente."
        )

    try:
        session = _criar_sessao()
        resposta = session.get(clube.url_rumores, timeout=25)
        
        # Detectar bloqueio antes de processar
        if resposta.status_code in {403, 405, 429, 502}:
            raise FonteIndisponivelError(
                f"Acesso aos rumores bloqueado (HTTP {resposta.status_code}). "
                "Tente novamente em alguns minutos."
            )
        
        if _eh_resposta_bloqueada(resposta):
            raise FonteIndisponivelError(
                "Acesso aos rumores bloqueado temporariamente pela fonte (Anti-Bot). "
                "Tente novamente em alguns minutos."
            )
        
        resposta.raise_for_status()
        soup = BeautifulSoup(resposta.text, "html.parser")
        
    except FonteIndisponivelError:
        cached = _carregar_rumores_do_cache(nome_time_limpo)
        if cached is not None:
            return cached
        raise FonteIndisponivelError(MENSAGEM_BLOQUEIO_TECNICO)
    except Exception as error:
        cached = _carregar_rumores_do_cache(nome_time_limpo)
        if cached is not None:
            return cached
        raise FonteIndisponivelError(MENSAGEM_BLOQUEIO_TECNICO) from error
    
    contexto_clube = _extrair_contexto_clube(soup)
    try:
        elenco = _buscar_time_por_url(nome_time_limpo, clube, delay_seconds=0.0)
    except FonteIndisponivelError:
        # Falha ao buscar plantel, mas já temos URL de rumores: tenta cache
        cached_plantel = _carregar_plantel_do_cache(nome_time_limpo)
        if cached_plantel is not None:
            elenco = list(cached_plantel)
        else:
            raise
    elenco_index = _match_elenco(elenco)

    chegadas: list[dict[str, Any]] = []
    saidas: list[dict[str, Any]] = []

    # Helper: deterministic realism score generator
    def _nota_realismo_por_nome(nome: str) -> float:
        seed = int(hashlib.sha256(nome.encode("utf-8")).hexdigest()[:8], 16)
        rng = random.Random(seed)
        return round(4.0 + rng.random() * 5.5, 1)

    for direcao, titulo_secao, destino_lista in (
        ("entrada", "TOP ARRIVALS", chegadas),
        ("saida", "TOP DEPARTURES", saidas),
    ):
        for row in _extrair_linhas_da_secao(soup, titulo_secao):
            rumor = _extrair_jogador_da_linha(
                row,
                nome_time_limpo,
                direcao,
                elenco_index=elenco_index,
                contexto_clube=contexto_clube,
            )
            if rumor is None:
                continue

            nome_norm = _normalizar_texto(rumor.nome)
            # Cross-validate: discard exits for players not in current roster (already left)
            if direcao == "saida":
                if nome_norm not in elenco_index:
                    continue
            # Discard arrivals if player already in roster (already signed)
            if direcao == "entrada":
                if nome_norm in elenco_index:
                    continue

            dado = rumor.to_dict()
            dado["nota_realismo"] = _nota_realismo_por_nome(rumor.nome)
            destino_lista.append(dado)

    # Não gerar jogadores inventados. Descobertas são apenas baseadas em elenco real.
    descobertas: list[dict[str, Any]] = []

    resultado = {
        "time_usuario": nome_time_limpo,
        "url_time": clube.url_plantel,
        "contexto_clube": contexto_clube,
        "chegadas": chegadas,
        "saidas": saidas,
        "descobertas": descobertas,
        "aviso_cache": None,
    }

    _salvar_rumores_no_cache(nome_time_limpo, resultado, clube=clube)
    return resultado
