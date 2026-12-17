CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.demonstracoes_contabeis (
    data_referencia DATE NOT NULL,
    ano SMALLINT NOT NULL,
    trimestre SMALLINT NOT NULL CHECK (trimestre BETWEEN 1 AND 4),
    reg_ans TEXT NOT NULL,
    cd_conta_contabil TEXT NOT NULL,
    descricao TEXT,
    vl_saldo_inicial NUMERIC(18, 2),
    vl_saldo_final NUMERIC(18, 2),
    arquivo TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_demonstracoes_arquivo
ON raw.demonstracoes_contabeis (arquivo);

CREATE TABLE IF NOT EXISTS raw.operadoras (
    registro_operadora TEXT NOT NULL,
    cnpj TEXT,
    razao_social TEXT,
    nome_fantasia TEXT,
    modalidade TEXT,
    cidade TEXT,
    uf TEXT,
    regiao_de_comercializacao TEXT,
    data_registro_ans DATE,
    data_descredenciamento DATE,
    motivo_descredenciamento TEXT,
    situacao TEXT NOT NULL CHECK (situacao IN ('ativa', 'cancelada')),
    arquivo TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.controle_cargas (
    arquivo TEXT PRIMARY KEY,
    linhas INTEGER NOT NULL,
    carregado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
