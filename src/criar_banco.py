"""Cria o schema raw, onde a ingestão grava os arquivos da ANS sem transformação.

O resto do modelo (staging e marts) é criado pelo dbt.

Uso:
    python -m src.criar_banco
"""

from pathlib import Path

from src.banco import conectar

PASTA_SQL = Path(__file__).resolve().parent.parent / "sql" / "raw"


def main() -> None:
    with conectar() as conexao:
        for script in sorted(PASTA_SQL.glob("*.sql")):
            print(f"Executando {script.name}")
            conexao.execute(script.read_text(encoding="utf-8"))
    print("Banco pronto.")


if __name__ == "__main__":
    main()
