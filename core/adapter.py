import csv
import io
import math
from datetime import datetime


class SimcostaAdapter:
    """Padrão Adapter: converte dados da API (JSON) ou CSV do SiMCosta para o padrão interno."""

    @staticmethod
    def _to_float(valor):
        if valor is None:
            return None
        texto = str(valor).strip().replace(",", ".")
        if texto == "" or texto.lower() in ("nan", "null", "none", "-9999", "-999"):
            return None
        try:
            numero = float(texto)
            if math.isnan(numero) or math.isinf(numero):
                return None
            return numero
        except ValueError:
            return None

    @classmethod
    def _buscar_campo(cls, registro, chaves_exatas, termos_parciais):
        """Procura primeiro por nome exato e depois por correspondência parcial (ignorando flags/QC)."""
        for chave in chaves_exatas:
            if chave in registro:
                val = cls._to_float(registro[chave])
                if val is not None:
                    return val

        ignorar = ("flag", "qc", "status", "std", "min", "max")
        for chave, bruto in registro.items():
            chave_limpa = str(chave).strip().lower()
            if any(p in chave_limpa for p in ignorar):
                continue
            if any(termo in chave_limpa for termo in termos_parciais):
                val = cls._to_float(bruto)
                if val is not None:
                    return val
        return None

    @staticmethod
    def _extrair_timestamp(registro):
        chaves_lower = {str(k).strip().lower(): v for k, v in registro.items() if k is not None}

        for campo_dt in ("timestamp", "data_hora", "datetime", "date", "data"):
            if campo_dt in chaves_lower and str(chaves_lower[campo_dt]).strip():
                return str(chaves_lower[campo_dt]).strip()

        if all(k in chaves_lower for k in ("year", "month", "day", "hour")):
            try:
                ano = int(float(chaves_lower["year"]))
                mes = int(float(chaves_lower["month"]))
                dia = int(float(chaves_lower["day"]))
                hora = int(float(chaves_lower["hour"]))
                minuto = int(float(chaves_lower.get("minute") or 0))
                segundo = int(float(chaves_lower.get("second") or 0))
                return f"{ano:04d}-{mes:02d}-{dia:02d} {hora:02d}:{minuto:02d}:{segundo:02d}"
            except (ValueError, TypeError):
                pass

        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _normalizar_optico(valor):
        """Corrige pequenos ruídos negativos de calibração (-1.0 a 0.0) em sensores ópticos."""
        if valor is not None and -1.0 <= valor < 0.0:
            return 0.0
        return valor

    @staticmethod
    def _validar(temp, sal, chl, turb):
        if temp is not None and not (5.0 <= temp <= 40.0):
            return "TEMP_INVALIDA"
        if sal is not None and not (0.0 <= sal <= 45.0):
            return "SAL_INVALIDA"
        if chl is not None and not (0.0 <= chl <= 250.0):
            return "CLOROFILA_INVALIDA"
        if turb is not None and not (0.0 <= turb <= 1000.0):
            return "TURBIDEZ_INVALIDA"
        return None

    @classmethod
    def normalizar_json(cls, dados_brutos):
        saida = []
        cont_temp = cont_sal = cont_chl = cont_turb = 0

        for row in dados_brutos:
            if not isinstance(row, dict):
                continue

            temp = cls._buscar_campo(
                row,
                ("Average_Temperature_deg_C", "water_temperature", "Avg_W_Tmp1", "Avg_W_Tmp2"),
                ("temperature", "w_tmp", "temp", "tmp"),
            )
            sal = cls._buscar_campo(
                row,
                ("Average_Salinity", "salinity", "Avg_Sal"),
                ("salinity", "sal"),
            )
            chl = cls._normalizar_optico(
                cls._buscar_campo(
                    row,
                    ("Average_Chlorophyll", "chlorophyll", "Avg_Chl", "Avg_Chl_Fluo"),
                    ("chlorophyll", "clorof", "chl", "fluo"),
                )
            )
            turb = cls._normalizar_optico(
                cls._buscar_campo(
                    row,
                    ("Average_Turbidity", "turbidity", "Avg_Turb", "Avg_Turb_NTU"),
                    ("turbidity", "turb", "ntu"),
                )
            )

            if temp is not None:
                cont_temp += 1
            if sal is not None:
                cont_sal += 1
            if chl is not None:
                cont_chl += 1
            if turb is not None:
                cont_turb += 1

            if any(v is not None for v in (temp, sal, chl, turb)):
                saida.append({
                    "data_hora": cls._extrair_timestamp(row),
                    "temperatura": temp,
                    "salinidade": sal,
                    "clorofila": chl,
                    "turbidez": turb,
                    "flag_validacao": cls._validar(temp, sal, chl, turb),
                })

        print(
            f"[Adapter] Leituras válidas extraídas -> Temp: {cont_temp} | "
            f"Sal: {cont_sal} | Clorofila: {cont_chl} | Turbidez: {cont_turb}"
        )
        return saida

    @classmethod
    def normalizar_csv(cls, conteudo_texto):
        linhas = [l for l in conteudo_texto.splitlines() if l.strip() and not l.startswith("#")]
        if not linhas:
            return []

        delimitador = ";" if linhas[0].count(";") > linhas[0].count(",") else ","
        leitor = csv.DictReader(io.StringIO("\n".join(linhas)), delimiter=delimitador)
        saida = []

        for row in leitor:
            temp = cls._buscar_campo(row, (), ("temperature", "temp", "tmp"))
            sal = cls._buscar_campo(row, (), ("salinity", "sal"))
            chl = cls._normalizar_optico(cls._buscar_campo(row, (), ("chlorophyll", "clorof", "chl", "fluo")))
            turb = cls._normalizar_optico(cls._buscar_campo(row, (), ("turbidity", "turb", "ntu")))

            if any(v is not None for v in (temp, sal, chl, turb)):
                saida.append({
                    "data_hora": cls._extrair_timestamp(row),
                    "temperatura": temp,
                    "salinidade": sal,
                    "clorofila": chl,
                    "turbidez": turb,
                    "flag_validacao": cls._validar(temp, sal, chl, turb),
                })

        return saida