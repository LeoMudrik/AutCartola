"""Gera pontuacoes.xlsx (Excel formatado) com as pontuações coletadas pelo robô.

Uso sozinho (converte o pontuacoes.csv já existente, sem coletar de novo):
    .\\venv\\Scripts\\python planilha.py
"""
import csv
import sys
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BASE = Path(__file__).parent
FONTE = "Arial"
LARANJA = "FF6B1A"  # cor do Cartola
CINZA = "F2F2F2"
BORDA = Border(*(Side(style="thin", color="D9D9D9"),) * 4)

LINHA_TITULO = 1
LINHA_INFO = 2
LINHA_CABECALHO = 4


def salvar_xlsx(dados: dict, rodadas: list[int], caminho: Path | None = None) -> Path:
    """dados: {time: {rodada: pontos (int) ou None} | 'mensagem de erro'}."""
    caminho = caminho or BASE / "pontuacoes.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Pontuações"
    ws.sheet_view.showGridLines = False

    n_rod = len(rodadas)
    col_media = 2 + n_rod
    col_total = col_media + 1
    col_erro = col_total + 1
    ultima_col = col_erro if any(isinstance(v, str) for v in dados.values()) else col_total

    # Título e informações
    ws.cell(LINHA_TITULO, 1, f"Cartola FC — pontuação por rodada ({rodadas[0]}ª a {rodadas[-1]}ª)")
    ws.cell(LINHA_TITULO, 1).font = Font(name=FONTE, size=14, bold=True, color=LARANJA)
    ws.cell(
        LINHA_INFO, 1,
        f"Pontos sem decimais (cortados, não arredondados). 0 = time não escalado na rodada. "
        f"Vazio = rodada ainda não jogada. Fonte: cartola.globo.com, coletado em "
        f"{datetime.now():%d/%m/%Y %H:%M}.",
    )
    ws.cell(LINHA_INFO, 1).font = Font(name=FONTE, size=9, italic=True, color="595959")

    # Cabeçalho
    cabecalho = ["Time", *[f"{r}ª" for r in rodadas], "Média", "Total"]
    if ultima_col == col_erro:
        cabecalho.append("Erro")
    for c, texto in enumerate(cabecalho, 1):
        cel = ws.cell(LINHA_CABECALHO, c, texto)
        cel.font = Font(name=FONTE, bold=True, color="FFFFFF")
        cel.fill = PatternFill("solid", fgColor=LARANJA)
        cel.alignment = Alignment(horizontal="center", vertical="center")
        cel.border = BORDA

    # Linhas dos times
    linha = LINHA_CABECALHO
    for time, pontos in dados.items():
        linha += 1
        zebra = PatternFill("solid", fgColor=CINZA) if linha % 2 else None
        ws.cell(linha, 1, time).font = Font(name=FONTE, bold=True)
        ini = get_column_letter(2)
        fim = get_column_letter(1 + n_rod)
        for i, r in enumerate(rodadas):
            v = None if isinstance(pontos, str) else pontos.get(r)
            ws.cell(linha, 2 + i, v)
        # Média e total ignoram rodadas vazias (não jogadas); IFERROR cobre time sem nenhum dado.
        ws.cell(linha, col_media, f"=IFERROR(AVERAGE({ini}{linha}:{fim}{linha}),\"\")")
        ws.cell(linha, col_total, f"=SUM({ini}{linha}:{fim}{linha})")
        ws.cell(linha, col_media).number_format = "0.0"
        ws.cell(linha, col_total).number_format = "0"
        if isinstance(pontos, str):
            ws.cell(linha, col_erro, pontos).font = Font(name=FONTE, color="C00000")
        for c in range(1, ultima_col + 1):
            cel = ws.cell(linha, c)
            cel.border = BORDA
            if c > 1:
                cel.alignment = Alignment(horizontal="center")
                if cel.font.name != FONTE or c in (col_media, col_total):
                    cel.font = Font(name=FONTE, bold=c in (col_media, col_total))
            if zebra and c in (1, col_media, col_total):
                cel.fill = zebra
    ultima_linha = linha

    # Escala de cores nas pontuações: vermelho (baixa) -> amarelo -> verde (alta)
    if ultima_linha > LINHA_CABECALHO:
        faixa = f"B{LINHA_CABECALHO + 1}:{get_column_letter(1 + n_rod)}{ultima_linha}"
        ws.conditional_formatting.add(faixa, ColorScaleRule(
            start_type="min", start_color="F8696B",
            mid_type="percentile", mid_value=50, mid_color="FFEB84",
            end_type="max", end_color="63BE7B",
        ))
        ws.cell(LINHA_CABECALHO, 2).comment = Comment(
            "Cores: vermelho = pontuação baixa, verde = alta (comparando todas as células).",
            "Robô Cartola",
        )

    # Larguras, congelar cabeçalho/coluna do time e filtro
    # Nomes em negrito ocupam mais espaço: largura ~1,2x o número de caracteres.
    ws.column_dimensions["A"].width = max(28, int(max((len(t) for t in dados), default=10) * 1.2) + 2)
    for c in range(2, 2 + n_rod):
        ws.column_dimensions[get_column_letter(c)].width = 6.5
    ws.column_dimensions[get_column_letter(col_media)].width = 9
    ws.column_dimensions[get_column_letter(col_total)].width = 9
    if ultima_col == col_erro:
        ws.column_dimensions[get_column_letter(col_erro)].width = 50
    ws.row_dimensions[LINHA_CABECALHO].height = 22
    ws.freeze_panes = ws.cell(LINHA_CABECALHO + 1, 2)
    ws.auto_filter.ref = f"A{LINHA_CABECALHO}:{get_column_letter(ultima_col)}{ultima_linha}"

    wb.save(caminho)
    return caminho


def ler_csv(caminho: Path) -> tuple[dict, list[int]]:
    """Lê o pontuacoes.csv gerado pelo robô (uma linha por time)."""
    with caminho.open(encoding="utf-8-sig", newline="") as f:
        linhas = list(csv.reader(f, delimiter=";"))
    cab = linhas[0]
    rodadas = [int(c.rstrip("ª")) for c in cab[1:] if c.rstrip("ª").isdigit()]
    dados = {}
    for lin in linhas[1:]:
        if not lin:
            continue
        erro = lin[cab.index("erro")] if "erro" in cab and len(lin) > cab.index("erro") else ""
        if erro:
            dados[lin[0]] = erro
        else:
            dados[lin[0]] = {r: (int(lin[1 + i]) if lin[1 + i] != "" else None) for i, r in enumerate(rodadas)}
    return dados, rodadas


if __name__ == "__main__":
    origem = Path(sys.argv[1]) if len(sys.argv) > 1 else BASE / "pontuacoes.csv"
    dados, rodadas = ler_csv(origem)
    print("Planilha salva em", salvar_xlsx(dados, rodadas))
