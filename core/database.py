import os
import sqlite3
import json

class DBManager:
    def __init__(self, db_path="data/oceano_alerta.db"):
        self.db_path = db_path
        pasta = os.path.dirname(db_path)
        if pasta:
            os.makedirs(pasta, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, timeout=30)

    def criar_tabelas(self):
        cur = self.conn.cursor()

        # Recria apenas os metadados de boia caso o esquema antigo seja diferente
        cur.execute("PRAGMA table_info(boia)")
        colunas_boia = {row[1] for row in cur.fetchall()}
        if colunas_boia and "latitude" not in colunas_boia:
            cur.execute("DROP TABLE boia")

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS boia (
                id TEXT PRIMARY KEY,
                nome TEXT NOT NULL,
                latitude REAL,
                longitude REAL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS leitura_oceanografica (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                boia_id TEXT NOT NULL,
                data_hora TEXT NOT NULL,
                temperatura_agua REAL,
                salinidade REAL,
                clorofila REAL,
                turbidez REAL,
                flag_validacao TEXT DEFAULT NULL,
                UNIQUE(boia_id, data_hora)
            )
            """
        )
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_leitura_boia_data
            ON leitura_oceanografica (boia_id, data_hora DESC)
            """
        )

        # Remove qualquer registro antigo que não seja da RJ-4
        cur.execute("DELETE FROM boia WHERE id != ?", ("RJ-4",))
        cur.execute("DELETE FROM leitura_oceanografica WHERE boia_id != ?", ("RJ-4",))
        self.conn.commit()

    def cadastrar_boia(self, boia_id, nome, lat, lon):
        self.conn.execute(
            """
            INSERT OR REPLACE INTO boia (id, nome, latitude, longitude)
            VALUES (?, ?, ?, ?)
            """,
            (boia_id, nome, lat, lon),
        )
        self.conn.commit()

    def inserir_leituras_em_lote(self, boia_id, registros):
        if not registros:
            return 0
        antes = self.conn.total_changes
        self.conn.executemany(
            """
            INSERT OR IGNORE INTO leitura_oceanografica (
                boia_id, data_hora, temperatura_agua, salinidade,
                clorofila, turbidez, flag_validacao
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            registros,
        )
        self.conn.commit()
        return self.conn.total_changes - antes

    def obter_resumo_boia(self, boia_id="RJ-4"):
        cur = self.conn.cursor()
        cur.execute(
            """
            SELECT COUNT(*), MAX(data_hora)
            FROM leitura_oceanografica
            WHERE boia_id = ? AND flag_validacao IS NULL
            """,
            (boia_id,),
        )
        total, ultima = cur.fetchone()
        return {
            "total_leituras": total or 0,
            "ultima_leitura_boia": ultima or "--",
        }
    def carregar_seed_se_vazio(self, boia_id="RJ-4", seed_path="data/seed_rj4.json"):
        if not os.path.exists(seed_path):
            return 0

        cur = self.conn.cursor()
        cur.execute(
            """
            SELECT COUNT(*)
            FROM leitura_oceanografica
            WHERE boia_id = ? AND flag_validacao IS NULL
              AND (clorofila IS NOT NULL OR turbidez IS NOT NULL)
            """,
            (boia_id,),
        )
        if cur.fetchone()[0] > 0:
            return 0

        with open(seed_path, "r", encoding="utf-8") as f:
            registros = json.load(f)

        return self.inserir_leituras_em_lote(boia_id, registros)
    
    def fechar_conexao(self):
        if self.conn:
            self.conn.close()
