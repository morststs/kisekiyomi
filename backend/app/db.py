"""DuckDB 接続とスキーマ。"""
import duckdb

EXTENSIONS = ("vss", "fts")


def connect(path: str, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(path, read_only=read_only)
    for ext in EXTENSIONS:
        con.install_extension(ext)
        con.load_extension(ext)
    con.execute("SET hnsw_enable_experimental_persistence = true")
    return con


def init_schema(con: duckdb.DuckDBPyConnection, dim: int | None = None) -> None:
    con.execute("""
        CREATE TABLE IF NOT EXISTS places (
            place_id VARCHAR PRIMARY KEY, name VARCHAR, address VARCHAR, prefecture VARCHAR, city VARCHAR,
            types VARCHAR[], type_label VARCHAR, lat DOUBLE, lng DOUBLE, status VARCHAR,
            fetched_at TIMESTAMPTZ DEFAULT now())
    """)
    if dim is not None:
        con.execute(f"""
            CREATE TABLE IF NOT EXISTS visits (
                id VARCHAR PRIMARY KEY, kind VARCHAR, start_ts TIMESTAMPTZ, end_ts TIMESTAMPTZ,
                start_local VARCHAR, end_local VARCHAR, place_id VARCHAR, semantic_type VARCHAR,
                lat DOUBLE, lng DOUBLE, text VARCHAR, text_bigram VARCHAR, text_hash VARCHAR,
                embedding FLOAT[{dim}])
        """)
