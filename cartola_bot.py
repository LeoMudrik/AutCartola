"""Robô do Cartola FC usando Playwright, conectado ao seu Chrome normal.

Fluxo:
  1. Rode abrir_chrome.bat: abre o Chrome normal com a porta 9222 ligada.
  2. Faça o login no Cartola nesse Chrome, como sempre (o captcha é resolvido por você).
  3. Rode este script: ele se conecta ao Chrome já aberto e assume a partir daí.

Como o navegador não é aberto pelo Playwright, o site o vê como um Chrome comum.
"""
import csv
import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import Page, TimeoutError as PWTimeout, sync_playwright

from planilha import salvar_xlsx

load_dotenv()

HOME_URL = "https://cartola.globo.com"
CDP_URL = os.getenv("CDP_URL", "http://localhost:9222")
TIMEOUT_MS = 20_000
LOGIN_MANUAL_TIMEOUT_MS = int(os.getenv("LOGIN_MANUAL_TIMEOUT_S", "300")) * 1000
BASE = Path(__file__).parent
SCREENSHOTS = BASE / "screenshots"
RODADA_DE = int(os.getenv("RODADA_DE", "19"))
RODADA_ATE = int(os.getenv("RODADA_ATE", "38"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("cartola")


class EtapaFalhou(Exception):
    pass


def salvar_screenshot(page: Page, nome: str) -> Path:
    SCREENSHOTS.mkdir(exist_ok=True)
    caminho = SCREENSHOTS / f"{datetime.now():%Y%m%d_%H%M%S}_{nome}.png"
    page.screenshot(path=str(caminho), full_page=True)
    log.info("Screenshot salva em %s", caminho)
    return caminho


def link_escalar(page: Page):
    # Há vários links para #!/fantasy (alguns escondidos no menu, ex.: "Dashboard"):
    # filtra pelo texto e só pelos visíveis.
    return page.locator(
        'a[href*="#!/fantasy"]:visible', has_text=re.compile(r"escalar o time", re.I)
    ).first


def botao_fechar_fim_de_rodada(page: Page):
    """Botão X do aviso 'FIM DE RODADA' (aparece na 1ª entrada após a rodada).

    Ainda não temos o HTML exato do X: procura o primeiro botão/link de fechar dentro
    do bloco que contém o título 'Fim de rodada'.
    """
    titulo = (
        "//*[translate(normalize-space(text()), 'abcdefghijklmnopqrstuvwxyz', "
        "'ABCDEFGHIJKLMNOPQRSTUVWXYZ')='FIM DE RODADA']"
    )
    return page.locator(
        f"xpath={titulo}/ancestor::*[.//button or .//*[@role='button']][1]"
        "//*[self::button or @role='button' or contains(@class,'close') "
        "or contains(@class,'fechar') or contains(translate(@aria-label,'FECHAR','fechar'),'fechar')]"
    ).first


def fechar_avisos(page: Page, duracao_ms: int = 8_000) -> None:
    """Vigia a tela por alguns segundos e fecha os avisos que aparecerem:
    - card de notificações -> 'Agora não'
    - 'FIM DE RODADA' -> X
    Os avisos podem surgir com atraso, por isso a vigia em vez de uma checagem única.
    """
    fim = page.evaluate("Date.now()") + duracao_ms
    while page.evaluate("Date.now()") < fim:
        notif = page.locator('button[title="Agora não"]:visible').first
        if notif.count():
            notif.click()
            log.info("Aviso de notificações fechado ('Agora não')")
            continue
        rodada = page.locator("text=/^\\s*fim de rodada\\s*$/i").first
        if rodada.count() and rodada.is_visible():
            x = botao_fechar_fim_de_rodada(page)
            if x.count():
                x.click()
            else:
                page.keyboard.press("Escape")
            log.info("Aviso 'Fim de rodada' fechado")
            page.wait_for_timeout(1_000)
            continue
        page.wait_for_timeout(500)


def pegar_aba_cartola(browser) -> Page:
    """Usa a aba do Cartola que já está aberta; se não houver, abre uma."""
    for context in browser.contexts:
        for page in context.pages:
            if "cartola.globo.com" in page.url or "globo" in page.url:
                page.bring_to_front()
                log.info("Usando aba já aberta: %s", page.url)
                return page
    page = browser.contexts[0].new_page()
    page.goto(HOME_URL, wait_until="domcontentloaded")
    return page


def aguardar_login(page: Page) -> None:
    """Confere se está logado; se não, espera você logar no Chrome."""
    # Começa sempre pela página inicial do Cartola (onde fica o "Escalar o time"),
    # a não ser que a aba esteja no meio do login da Globo.
    if "cartola.globo.com" in page.url and "antessala" not in page.url:
        page.goto(HOME_URL, wait_until="domcontentloaded")
    try:
        link_escalar(page).wait_for(state="visible", timeout=5_000)
        log.info("Conta já está logada")
        return
    except PWTimeout:
        pass
    log.warning(
        ">>> Faça o LOGIN no Chrome (e-mail, senha e captcha). Aguardando até %s s...",
        LOGIN_MANUAL_TIMEOUT_MS // 1000,
    )
    try:
        page.wait_for_url("**cartola.globo.com/**", timeout=LOGIN_MANUAL_TIMEOUT_MS)
        fechar_avisos(page, duracao_ms=3_000)
        link_escalar(page).wait_for(state="visible", timeout=LOGIN_MANUAL_TIMEOUT_MS)
    except PWTimeout as e:
        raise EtapaFalhou("Login não foi concluído a tempo") from e
    log.info("Login detectado")


def ir_para_escalacao(page: Page) -> None:
    fechar_avisos(page, duracao_ms=2_000)
    try:
        link_escalar(page).click(timeout=TIMEOUT_MS)
    except PWTimeout as e:
        raise EtapaFalhou("Botão 'Escalar o time' não encontrado") from e
    page.wait_for_url("**#!/fantasy**", timeout=TIMEOUT_MS)
    fechar_avisos(page, duracao_ms=int(os.getenv("VIGIA_AVISOS_S", "10")) * 1000)
    log.info("Tela de escalação aberta: %s", page.url)


def _normalizar(texto: str) -> str:
    return " ".join(texto.split()).casefold()


def buscar_time(page: Page, nome: str, cartoleiro: str = "") -> None:
    """Digita o nome no campo 'Buscar', aperta Enter e abre o time com o nome exato.

    Se houver mais de um time com o mesmo nome, desempata pelo nome do cartoleiro.
    """
    log.info("Buscando o time '%s'", nome)
    busca = page.locator('input[placeholder="Buscar"]:visible').first
    # A tela de resultados (principalmente "Sem resultados") cobre o campo de busca do topo:
    # nesse caso volta para a escalação antes de buscar.
    if "#!/busca" in page.url or not busca.count():
        page.goto(f"{HOME_URL}/#!/fantasy", wait_until="domcontentloaded")
        fechar_avisos(page, duracao_ms=3_000)
    busca.click(timeout=TIMEOUT_MS)
    # Alguns caracteres (ex.: %) quebram a busca do site; a comparação depois usa o nome completo.
    busca.fill(" ".join(re.sub(r"[%#&?/\\]", " ", nome).split()))
    busca.press("Enter")
    page.wait_for_url("**#!/busca**", timeout=TIMEOUT_MS)

    cards = page.locator(".cartola-card-thin__nome:has(.cartola-card-thin__nome__time)")
    try:
        cards.first.wait_for(state="visible", timeout=TIMEOUT_MS)
    except PWTimeout as e:
        raise EtapaFalhou(f"Nenhum resultado na busca por '{nome}'") from e
    page.wait_for_timeout(1_000)  # deixa a lista de resultados terminar de carregar

    alvo = _normalizar(nome)
    candidatos = []  # (índice, nome do cartoleiro)
    vistos = []
    for i in range(cards.count()):
        card = cards.nth(i)
        nome_time = card.locator(".cartola-card-thin__nome__time").inner_text()
        dono = card.locator(".cartola-card-thin__nome__cartoleiro")
        nome_dono = dono.first.inner_text() if dono.count() else ""
        vistos.append(f"{nome_time} ({nome_dono})")
        if _normalizar(nome_time) == alvo:
            candidatos.append((i, nome_dono))

    if not candidatos:
        raise EtapaFalhou(f"Time '{nome}' não está nos resultados: {vistos}")
    escolhido = candidatos[0][0]
    if len(candidatos) > 1:
        iguais = [i for i, d in candidatos if cartoleiro and _normalizar(d) == _normalizar(cartoleiro)]
        if len(iguais) != 1:
            raise EtapaFalhou(
                f"Há {len(candidatos)} times chamados '{nome}' e o cartoleiro "
                f"'{cartoleiro}' não desempata: {vistos}"
            )
        escolhido = iguais[0]
    elif cartoleiro and _normalizar(candidatos[0][1]) != _normalizar(cartoleiro):
        log.warning(
            "'%s': cartoleiro no site é '%s', na lista é '%s' — seguindo mesmo assim",
            nome, candidatos[0][1], cartoleiro,
        )
    cards.nth(escolhido).locator(".cartola-card-thin__nome__time").click()
    page.wait_for_url("**#!/time/**", timeout=TIMEOUT_MS)
    log.info("Página do time aberta: %s", page.url)


def ler_pontuacoes(page: Page, de: int = 19, ate: int = 38) -> dict[int, float | None]:
    """Página de outro time: seletor de rodada. Página do seu time: gráfico de performance."""
    seletor = page.locator(".cartola-time-adv__dropdown")
    grafico = page.locator("grafico-de-performance .highcharts-point")
    try:
        seletor.or_(grafico).first.wait_for(state="attached", timeout=TIMEOUT_MS)
    except PWTimeout as e:
        raise EtapaFalhou("Nem o seletor de rodada nem o gráfico carregaram") from e
    if seletor.count():
        return ler_pontuacoes_por_rodada(page, de, ate)
    return ler_pontuacoes_grafico(page, de, ate)


def ler_pontuacoes_por_rodada(page: Page, de: int, ate: int) -> dict[int, float | None]:
    """Escolhe cada rodada no seletor 'RODADA N' e lê o valor de 'PONTUAÇÃO'.

    Rodadas que não existem no seletor (ainda não jogadas) ficam como None.
    """
    time_id = page.url.rstrip("/").split("/")[-1]
    dropdown = page.locator(".cartola-time-adv__dropdown")
    valor = page.locator(".metricas-resumo .metrica:has(h2.titulo:text-is('Pontuação')) .valor").first
    pontos: dict[int, float | None] = {r: None for r in range(de, ate + 1)}
    for rodada in range(de, ate + 1):
        opcao = dropdown.locator(f'label.cartola-dropdown-bg__opcao:has(input[value="{rodada}"])')
        if not opcao.count():
            continue  # rodada ainda não jogada
        dropdown.locator(".cartola-dropdown-bg").click()
        try:
            with page.expect_response(
                lambda r: f"/time/id/{time_id}/{rodada}" in r.url, timeout=TIMEOUT_MS
            ):
                opcao.click()
        except PWTimeout:
            log.warning("Rodada %s: API não respondeu, lendo o que está na tela", rodada)
        page.wait_for_timeout(400)  # deixa a tela atualizar com a resposta
        sem_escalacao = page.get_by_text(f"Não há escalação disponível para a rodada {rodada}")
        try:
            valor.or_(sem_escalacao).first.wait_for(state="visible", timeout=10_000)
        except PWTimeout:
            log.warning("Rodada %s: pontuação não apareceu", rodada)
            continue
        if sem_escalacao.count():
            log.info("Rodada %s: time não escalado -> 0", rodada)
            pontos[rodada] = 0.0
            continue
        texto = valor.get_attribute("aria-label") or valor.inner_text()
        m = re.search(r"-?\d+(?:[.,]\d+)?", texto or "")
        if m:
            pontos[rodada] = float(m.group().replace(",", "."))
        else:
            log.warning("Rodada %s: pontuação não encontrada (%r)", rodada, texto)
    return pontos


def ler_pontuacoes_grafico(page: Page, de: int = 19, ate: int = 38) -> dict[int, float | None]:
    """Lê do gráfico 'performance rodada a rodada' a pontuação de cada rodada.

    Passa o mouse em cada barra e lê o tooltip ("113.38 pontos"). A rodada de cada
    barra é descoberta pela posição do rótulo do eixo (19ª, 20ª...) logo abaixo dela.
    Rodadas ainda não jogadas ficam como None.
    """
    grafico = page.locator("grafico-de-performance")
    try:
        grafico.locator(".highcharts-point").first.wait_for(state="attached", timeout=TIMEOUT_MS)
    except PWTimeout as e:
        raise EtapaFalhou("Gráfico de performance não carregou") from e
    grafico.scroll_into_view_if_needed()

    # Para cada barra, descobre a rodada pelo rótulo do eixo X mais próximo na horizontal.
    rodada_por_barra = page.evaluate(
        """() => {
          const g = document.querySelector('grafico-de-performance');
          const labels = [...g.querySelectorAll('.highcharts-xaxis-labels text')].map(t => {
            const r = t.getBoundingClientRect();
            return {rodada: parseInt(t.textContent), x: r.left + r.width / 2};
          });
          return [...g.querySelectorAll('.highcharts-point')].map(b => {
            const r = b.getBoundingClientRect(), x = r.left + r.width / 2;
            let melhor = null, dist = Infinity;
            for (const l of labels) { const d = Math.abs(l.x - x); if (d < dist) { dist = d; melhor = l.rodada; } }
            return melhor;
          });
        }"""
    )
    barras = grafico.locator(".highcharts-point")
    tooltip = grafico.locator(".highcharts-tooltip").first
    pontos: dict[int, float | None] = {r: None for r in range(de, ate + 1)}
    for i, rodada in enumerate(rodada_por_barra):
        if rodada is None or not (de <= rodada <= ate):
            continue
        barras.nth(i).hover(force=True)
        page.wait_for_timeout(250)
        texto = tooltip.text_content() or ""
        m = re.search(r"-?\d+(?:[.,]\d+)?", texto)
        if not m:
            log.warning("Rodada %s: tooltip sem número (%r)", rodada, texto)
            continue
        pontos[rodada] = float(m.group().replace(",", "."))
    return pontos


def sem_decimais(pontos: float | None) -> int | None:
    """Pontuação sem os decimais, cortando, sem arredondar (113.38 -> 113, 117.91 -> 117)."""
    return None if pontos is None else int(pontos)


def salvar_csv(dados: dict[str, dict[int, float | None] | str]) -> Path:
    """Uma linha por time, uma coluna por rodada. Times que falharam ficam com o erro."""
    caminho = BASE / "pontuacoes.csv"
    rodadas = list(range(RODADA_DE, RODADA_ATE + 1))
    with caminho.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["time", *[f"{r}ª" for r in rodadas], "erro"])
        for time, pontos in dados.items():
            if isinstance(pontos, str):
                w.writerow([time, *[""] * len(rodadas), pontos])
            else:
                w.writerow([time, *["" if pontos.get(r) is None else sem_decimais(pontos[r]) for r in rodadas], ""])
    log.info("Resultado salvo em %s", caminho)
    return caminho


def ler_lista_times(arquivo: Path) -> list[tuple[str, str]]:
    """Lê 'Nome do time | Cartoleiro' por linha (linhas vazias e com # são ignoradas)."""
    times = []
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        nome, _, dono = linha.partition("|")
        times.append((nome.strip(), dono.strip()))
    return times


def coletar_times(page: Page, times: list[tuple[str, str]]) -> dict:
    dados = {}
    for n, (nome, cartoleiro) in enumerate(times, 1):
        log.info("[%d/%d] %s", n, len(times), nome)
        try:
            buscar_time(page, nome, cartoleiro)
            pontos = ler_pontuacoes(page, RODADA_DE, RODADA_ATE)
        except Exception as e:
            log.error("Falhou '%s': %s", nome, e)
            salvar_screenshot(page, f"erro_time_{n}")
            dados[nome] = str(e).splitlines()[0]
            continue
        dados[nome] = pontos
        resumo = ", ".join(f"{r}ª={'—' if v is None else sem_decimais(v)}" for r, v in pontos.items())
        log.info("%s: %s", nome, resumo)
    return dados


def main() -> int:
    # Times: argumentos da linha de comando ("Nome" ou "Nome | Cartoleiro") ou o arquivo times.txt.
    if sys.argv[1:]:
        times = [(a.partition("|")[0].strip(), a.partition("|")[2].strip()) for a in sys.argv[1:]]
    else:
        times = ler_lista_times(BASE / os.getenv("ARQUIVO_TIMES", "times.txt"))
    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(CDP_URL)
        except Exception:
            log.error(
                "Não consegui conectar ao Chrome em %s. Feche todas as janelas do Chrome "
                "abertas por abrir_chrome.bat, rode-o de novo e tente outra vez.",
                CDP_URL,
            )
            return 1
        page = pegar_aba_cartola(browser)
        etapa = "inicio"
        try:
            for etapa, func in [
                ("login", aguardar_login),
                ("escalacao", ir_para_escalacao),
            ]:
                func(page)
            etapa = "coleta"
            dados = coletar_times(page, times)
            salvar_csv(dados)
            rodadas = list(range(RODADA_DE, RODADA_ATE + 1))
            dados_int = {
                t: v if isinstance(v, str) else {r: sem_decimais(v.get(r)) for r in rodadas}
                for t, v in dados.items()
            }
            log.info("Planilha salva em %s", salvar_xlsx(dados_int, rodadas))
            salvar_screenshot(page, "sucesso")
            log.info("Fluxo concluído com sucesso")
            return 0
        except Exception as e:
            log.error("Falha na etapa '%s': %s", etapa, e)
            salvar_screenshot(page, f"erro_{etapa}")
            return 1
        # Não fecha o Chrome: ao sair, o robô só se desconecta e o navegador continua aberto.


if __name__ == "__main__":
    raise SystemExit(main())
