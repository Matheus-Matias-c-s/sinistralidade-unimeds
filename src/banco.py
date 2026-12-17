"""Conexão com o PostgreSQL a partir das variáveis do arquivo .env."""

import os

import psycopg
from dotenv import load_dotenv

load_dotenv()


def conectar() -> psycopg.Connection:
    """Abre uma conexão com o banco usando as variáveis do .env.

    autocommit=True: cada bloco `with conexao.transaction()` vira uma transação
    de verdade (sem ele, viraria savepoint dentro de uma transação única).
    """
    return psycopg.connect(
        autocommit=True,
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )
