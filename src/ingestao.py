"""Baixa os arquivos da ANS e grava no schema raw do PostgreSQL.

- Demonstrações contábeis trimestrais (um zip por trimestre, desde 2019).
- Cadastro de operadoras ativas e canceladas.

Cada zip de demonstrações só é carregado uma vez (tabela raw.controle_cargas).
Para recarregar um trimestre, use --recarregar.

Uso:
    python -m src.ingestao
    python -m src.ingestao --inicio 2023 --fim 2024
    python -m src.ingestao --sem-download
"""

import argparse
import csv
import io
import re
import zipfile
from datetime import date
from pathlib import Path

import requests

from src.banco import conectar

URL_BASE = "https://dadosabertos.ans.gov.br/FTP/PDA"
URL_DEMONSTRACOES = f"{URL_BASE}/demonstracoes_contabeis"
URL_CADASTROS = {
    "ativa": f"{URL_BASE}/operadoras_de_plano_de_saude_ativas/Relatorio_cadop.csv",
    "cancelada": (
        f"{URL_BASE}/operadoras_de_plano_de_saude_canceladas/Relatorio_cadop_canceladas.csv"
    ),
}

PASTA_RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
PASTA_DEMONSTRACOES = PASTA_RAW / "demonstracoes_contabeis"

PADRAO_ZIP = re.compile(r"^([1-4])T(\d{4})\.zip$", re.IGNORECASE)

COLUNAS_OPERADORAS = [
    "REGISTRO_OPERADORA",
    "CNPJ",
    "RAZAO_SOCIAL",
    "NOME_FANTASIA",
    "MODALIDADE",
    "CIDADE",
    "UF",
    "REGIAO_DE_COMERCIALIZACAO",
    "DATA_REGISTRO_ANS",
    "DATA_DESCREDENCIAMENTO",
    "MOTIVO_DO_DESCREDENCIAMENTO",
]


def baixar(url: str, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(destino.suffix + ".parcial")
    with requests.get(url, stream=True, timeout=120) as resposta:
        resposta.raise_for_status()
        with open(temporario, "wb") as arquivo:
            for bloco in resposta.iter_content(chunk_size=1 << 20):
                arquivo.write(bloco)
    temporario.replace(destino)


def trimestres_publicados(ano: int) -> list[str]:
    resposta = requests.get(f"{URL_DEMONSTRACOES}/{ano}/", timeout=60)
    if resposta.status_code == 404:
        return []
    resposta.raise_for_status()
    nomes = set(re.findall(r'href="([1-4]T\d{4}\.zip)"', resposta.text, re.IGNORECASE))
    return sorted(nomes)


def decodificar(conteudo: bytes) -> str:
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("latin-1")


def para_data(texto: str | None) -> date | None:
    if not texto:
        return None
    texto = texto.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
        return date.fromisoformat(texto)
    if re.fullmatch(r"\d{2}/\d{2}/\d{4}", texto):
        dia, mes, ano = texto.split("/")
        return date(int(ano), int(mes), int(dia))
    return None


def para_numero(texto: str | None) -> str | None:
    if texto is None:
        return None
    texto = texto.strip()
    if not texto:
        return None
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    return texto


def ler_csv(texto: str) -> csv.DictReader:
    leitor = csv.DictReader(io.StringIO(texto), delimiter=";")
    leitor.fieldnames = [nome.strip().strip('"').upper() for nome in leitor.fieldnames]
    return leitor


def linhas_demonstracoes(caminho_zip: Path, ano: int, trimestre: int):
    with zipfile.ZipFile(caminho_zip) as pacote:
        membros = [m for m in pacote.namelist() if m.lower().endswith(".csv")]
        if len(membros) != 1:
            raise ValueError(f"{caminho_zip.name}: esperado 1 CSV, encontrado {membros}")
        texto = decodificar(pacote.read(membros[0]))

    inicio_trimestre = date(ano, 3 * trimestre - 2, 1)
    for linha in ler_csv(texto):
        yield (
            para_data(linha.get("DATA")) or inicio_trimestre,
            ano,
            trimestre,
            linha["REG_ANS"].strip(),
            linha["CD_CONTA_CONTABIL"].strip(),
            (linha.get("DESCRICAO") or "").strip(),
            para_numero(linha.get("VL_SALDO_INICIAL")),
            para_numero(linha.get("VL_SALDO_FINAL")),
            caminho_zip.name,
        )


def carregar_demonstracoes(conexao, caminho_zip: Path, recarregar: bool) -> None:
    trimestre, ano = (int(g) for g in PADRAO_ZIP.match(caminho_zip.name).groups())
    ja_carregado = conexao.execute(
        "SELECT 1 FROM raw.controle_cargas WHERE arquivo = %s", (caminho_zip.name,)
    ).fetchone()
    if ja_carregado and not recarregar:
        print(f"{caminho_zip.name}: já carregado")
        return

    with conexao.transaction():
        conexao.execute(
            "DELETE FROM raw.demonstracoes_contabeis WHERE arquivo = %s", (caminho_zip.name,)
        )
        total = 0
        with conexao.cursor().copy(
            "COPY raw.demonstracoes_contabeis (data_referencia, ano, trimestre, reg_ans, "
            "cd_conta_contabil, descricao, vl_saldo_inicial, vl_saldo_final, arquivo) "
            "FROM STDIN"
        ) as copia:
            for linha in linhas_demonstracoes(caminho_zip, ano, trimestre):
                copia.write_row(linha)
                total += 1
        conexao.execute(
            "INSERT INTO raw.controle_cargas (arquivo, linhas) VALUES (%s, %s) "
            "ON CONFLICT (arquivo) DO UPDATE SET linhas = EXCLUDED.linhas, carregado_em = now()",
            (caminho_zip.name, total),
        )
    print(f"{caminho_zip.name}: {total:,} linhas".replace(",", "."))


def carregar_operadoras(conexao, arquivos: dict[str, Path]) -> None:
    with conexao.transaction():
        conexao.execute("TRUNCATE raw.operadoras")
        for situacao, caminho in arquivos.items():
            texto = decodificar(caminho.read_bytes())
            total = 0
            with conexao.cursor().copy(
                "COPY raw.operadoras (registro_operadora, cnpj, razao_social, nome_fantasia, "
                "modalidade, cidade, uf, regiao_de_comercializacao, data_registro_ans, "
                "data_descredenciamento, motivo_descredenciamento, situacao, arquivo) "
                "FROM STDIN"
            ) as copia:
                for linha in ler_csv(texto):
                    valores = [(linha.get(c) or "").strip() or None for c in COLUNAS_OPERADORAS]
                    valores[8] = para_data(valores[8])
                    valores[9] = para_data(valores[9])
                    copia.write_row([*valores, situacao, caminho.name])
                    total += 1
            print(f"{caminho.name}: {total:,} operadoras".replace(",", "."))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--inicio", type=int, default=2019)
    parser.add_argument("--fim", type=int, default=date.today().year)
    parser.add_argument("--sem-download", action="store_true")
    parser.add_argument("--recarregar", action="store_true")
    args = parser.parse_args()

    if not args.sem_download:
        for ano in range(args.inicio, args.fim + 1):
            for nome in trimestres_publicados(ano):
                destino = PASTA_DEMONSTRACOES / str(ano) / nome.upper()
                if not destino.exists():
                    print(f"Baixando {nome}")
                    baixar(f"{URL_DEMONSTRACOES}/{ano}/{nome}", destino)
        for url in URL_CADASTROS.values():
            print(f"Baixando {url.rsplit('/', 1)[1]}")
            baixar(url, PASTA_RAW / url.rsplit("/", 1)[1])

    zips = sorted(
        (z for z in PASTA_DEMONSTRACOES.glob("*/*.zip") if PADRAO_ZIP.match(z.name)),
        key=lambda z: (z.parent.name, z.name),
    )
    zips = [z for z in zips if args.inicio <= int(z.parent.name) <= args.fim]

    cadastros = {
        situacao: PASTA_RAW / url.rsplit("/", 1)[1] for situacao, url in URL_CADASTROS.items()
    }
    cadastros = {s: c for s, c in cadastros.items() if c.exists()}

    with conectar() as conexao:
        for caminho_zip in zips:
            carregar_demonstracoes(conexao, caminho_zip, args.recarregar)
        if cadastros:
            carregar_operadoras(conexao, cadastros)

    print("Ingestão concluída.")


if __name__ == "__main__":
    main()
