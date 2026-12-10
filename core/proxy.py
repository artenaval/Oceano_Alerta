import time
import requests


class SimcostaAPI:
    BASE_URL = "https://simcosta.furg.br/api/oceanic_data"
    PARAMS_LIST = (
        "Average_Salinity,"
        "Average_Chlorophyll,"
        "Average_Turbidity,"
        "Average_Temperature_deg_C"
    )

    BOIAS = {
        "RJ-4": {
            "api_id": 12,
            "nome": "Boia SiMCosta RJ-4 — Ilha de Cotunduba",
            "lat": -22.96,
            "lon": -43.15,
        },
    }

    def buscar_dados(self, boia_id="RJ-4", dias=7):
        if boia_id != "RJ-4":
            return [], "Boia não monitorada"

        info = self.BOIAS["RJ-4"]
        agora = int(time.time())
        inicio = agora - (dias * 24 * 3600)

        params = {
            "boiaID": info["api_id"],
            "type": "json",
            "time1": inicio,
            "time2": agora,
            "params": self.PARAMS_LIST,
        }

        try:
            print("\n[SiMCosta] Consultando API em tempo real para RJ-4 (Ilha de Cotunduba)...")
            resp = requests.get(self.BASE_URL, params=params, timeout=30)
            resp.raise_for_status()
            dados = resp.json()

            if isinstance(dados, list) and len(dados) > 0:
                print(f"[SiMCosta] Total recebido: {len(dados)} | Último registro: {dados[-1]}")
                return dados, "SiMCosta API (Tempo Real)"

            print("[SiMCosta] A API respondeu sem novos registros para RJ-4.")
            return [], "Banco Local (Sem novas leituras na API)"
        except Exception as erro:
            print(f"[SiMCosta] Erro ao consultar API: {erro}")
            return [], "Banco Local (API SiMCosta indisponível no momento)"


class SimcostaProxy:
    """Padrão Proxy com expiração automática (TTL) exclusivo para a boia RJ-4."""

    def __init__(self, ttl_segundos=300):
        self.api_real = SimcostaAPI()
        self.ttl_segundos = ttl_segundos
        self.cache = {}

    def obter_dados_boia(self, boia_id="RJ-4", forcar=False):
        agora = time.time()
        if boia_id != "RJ-4":
            return [], "Boia não monitorada", agora

        item_cache = self.cache.get("RJ-4")

        if not forcar and item_cache and (agora - item_cache["salvo_em"]) < self.ttl_segundos:
            return item_cache["dados"], "Cache Local (Padrão Proxy)", item_cache["salvo_em"]

        dados, origem = self.api_real.buscar_dados("RJ-4")
        self.cache["RJ-4"] = {"dados": dados, "salvo_em": agora}
        return dados, origem, agora