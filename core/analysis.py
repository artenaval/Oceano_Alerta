import sqlite3
from datetime import datetime, timedelta, timezone

FUSO_BRASILIA = timezone(timedelta(hours=-3))


def _utc_para_brasilia(data_iso):
    if not data_iso:
        return None
    texto = str(data_iso).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt_utc = datetime.strptime(texto[:19], fmt).replace(tzinfo=timezone.utc)
            return dt_utc.astimezone(FUSO_BRASILIA)
        except ValueError:
            continue
    return None


def _formatar_data_br(data_iso):
    dt_br = _utc_para_brasilia(data_iso)
    if dt_br:
        return dt_br.strftime("%d/%m/%Y %H:%M")
    return str(data_iso) if data_iso else "--"


def _formatar_hora_br(data_iso):
    dt_br = _utc_para_brasilia(data_iso)
    if dt_br:
        return dt_br.strftime("%H:%M")
    return str(data_iso)[11:16] if data_iso else "--"


class AnalisadorPesca:
    """Calcula o Índice de Adequação de Pesca (0 a 10) e avalia Temperatura e Salinidade em tempo real."""

    def __init__(self, db_path="data/oceano_alerta.db"):
        self.db_path = db_path
        self.temp_ideal = 21.5
        self.sal_ideal = 35.0
        self.peso_temp = 0.7
        self.peso_sal = 0.3

        self.sal_normal_min = 32.0
        self.sal_normal_max = 36.5
        self.sal_diluida_limite = 29.0

    def _calcular_indice(self, temp, sal):
        if temp is None or sal is None:
            return 0.0
        desvio_temp = min(abs(temp - self.temp_ideal) / 6.0, 1.0)
        desvio_sal = min(abs(sal - self.sal_ideal) / 3.0, 1.0)
        distancia = (desvio_temp * self.peso_temp) + (desvio_sal * self.peso_sal)
        return round(10.0 * (1.0 - distancia), 1)

    @staticmethod
    def _classificar_temp(temp):
        if temp is None:
            return "Indisponível", "amarelo"
        if 19.5 <= temp <= 24.5:
            return "Faixa Ideal", "verde"
        if 17.0 <= temp <= 27.0:
            return "Moderada", "amarelo"
        return "Atípica", "vermelho"

    def _classificar_sal(self, sals):
        if not sals or sals[-1] is None:
            return (
                "Indisponível",
                "amarelo",
                "Sem leitura válida de salinidade no momento.",
            )

        atual = sals[-1]
        recentes = [v for v in sals[-3:] if v is not None]
        media_recente = sum(recentes) / len(recentes) if recentes else atual

        if atual < self.sal_diluida_limite:
            return (
                "Água Diluída",
                "vermelho",
                f"Salinidade em {atual:.2f} psu (abaixo de {self.sal_diluida_limite:.1f} psu): "
                "indica diluição forte por água doce (chuvas/drenagem continental ou vazante acentuada).",
            )

        fora_agora = not (self.sal_normal_min <= atual <= self.sal_normal_max)
        fora_tendencia = not (self.sal_normal_min <= media_recente <= self.sal_normal_max)

        if fora_agora and fora_tendencia:
            motivo = "abaixo da faixa costeira (32,0–36,5 psu), sugerindo entrada de água doce/maré"
            if atual > self.sal_normal_max:
                motivo = "acima da faixa costeira (32,0–36,5 psu), associada a massa d'água mais salina"
            return (
                "Alterada",
                "amarelo",
                f"Salinidade em {atual:.2f} psu (média recente: {media_recente:.2f} psu): {motivo} "
                "(referência oceânica global: 35,0 psu).",
            )

        if fora_agora and not fora_tendencia:
            return (
                "Normal",
                "verde",
                f"Salinidade pontual em {atual:.2f} psu, mas dentro da faixa costeira habitual "
                f"({self.sal_normal_min:.1f}–{self.sal_normal_max:.1f} psu) na tendência recente ({media_recente:.2f} psu).",
            )

        return (
            "Normal",
            "verde",
            f"Salinidade em {atual:.2f} psu dentro da faixa costeira habitual "
            f"({self.sal_normal_min:.1f}–{self.sal_normal_max:.1f} psu; média oceânica: 35,0 psu).",
        )

    def gerar_boletim(self, boia_id, horas=24):
        query = """
        SELECT data_hora, temperatura_agua, salinidade
        FROM leitura_oceanografica
        WHERE boia_id = ? AND flag_validacao IS NULL
          AND (temperatura_agua IS NOT NULL OR salinidade IS NOT NULL)
        ORDER BY data_hora DESC LIMIT ?
        """
        with sqlite3.connect(self.db_path) as conn:
            leituras = conn.execute(query, (boia_id, horas)).fetchall()

        if not leituras:
            return {
                "erro": "Sem leituras válidas disponíveis.",
                "indice": "--",
                "status_pesca": "Indisponível",
                "cor": "amarelo",
                "dica": "Aguardando novas leituras de temperatura e salinidade.",
                "temp_atual": "--",
                "temp_status": "Indisponível",
                "temp_cor": "amarelo",
                "sal_atual": "--",
                "sal_status": "Indisponível",
                "sal_cor": "amarelo",
                "sal_explicacao": "Sem leituras válidas de salinidade.",
                "serie_horas": [],
                "serie_temp": [],
                "serie_sal": [],
            }

        leituras.reverse()
        temps = [r[1] for r in leituras if r[1] is not None]
        sals = [r[2] for r in leituras if r[2] is not None]

        temp_atual = temps[-1] if temps else None
        sal_atual = sals[-1] if sals else None
        indice = self._calcular_indice(temp_atual, sal_atual)

        temp_status, temp_cor = self._classificar_temp(temp_atual)
        sal_status, sal_cor, sal_explicacao = self._classificar_sal(sals)

        if indice >= 7.5:
            status, cor = "Ótimo para Pesca", "verde"
            dica = "Temperatura e salinidade atuais favoráveis para aproximação de cardumes."
        elif indice >= 5.0:
            status, cor = "Pesca Moderada", "amarelo"
            dica = "Condições razoáveis no momento; acompanhe maré e vento antes de sair."
        else:
            status, cor = "Condição Desfavorável", "vermelho"
            dica = "Águas fora do padrão ideal agora; avalie economizar combustível."

        return {
            "indice": indice,
            "status_pesca": status,
            "cor": cor,
            "dica": dica,
            "temp_atual": round(temp_atual, 2) if temp_atual is not None else "--",
            "temp_status": temp_status,
            "temp_cor": temp_cor,
            "sal_atual": round(sal_atual, 2) if sal_atual is not None else "--",
            "sal_status": sal_status,
            "sal_cor": sal_cor,
            "sal_explicacao": sal_explicacao,
            "serie_horas": [_formatar_hora_br(r[0]) for r in leituras],
            "serie_temp": [r[1] for r in leituras],
            "serie_sal": [r[2] for r in leituras],
        }


class AnalisadorAmbiental:
    """Avalia Clorofila (µg/L) e Turbidez (NTU) pela leitura mais recente e informa o horário em Brasília."""

    def __init__(self, db_path="data/oceano_alerta.db"):
        self.db_path = db_path
        self.limite_chl_atencao = 10.0   # µg/L
        self.limite_chl_alerta = 20.0    # µg/L
        self.limite_turb_atencao = 15.0  # NTU
        self.limite_turb_alerta = 30.0   # NTU

    def _classificar_clorofila(self, chl):
        if chl is None:
            return "Indisponível", "amarelo"
        if chl <= self.limite_chl_atencao:
            return "Equilibrada", "verde"
        if chl <= self.limite_chl_alerta:
            return "Elevada", "amarelo"
        return "Alta (Algas)", "vermelho"

    def _classificar_turbidez(self, turb):
        if turb is None:
            return "Indisponível", "amarelo"
        if turb <= self.limite_turb_atencao:
            return "Água Clara", "verde"
        if turb <= self.limite_turb_alerta:
            return "Moderada", "amarelo"
        return "Muito Turva", "vermelho"

    def gerar_alerta(self, boia_id, horas=24):
        query = """
        SELECT data_hora, clorofila, turbidez
        FROM leitura_oceanografica
        WHERE boia_id = ? AND flag_validacao IS NULL
          AND (clorofila IS NOT NULL OR turbidez IS NOT NULL)
        ORDER BY data_hora DESC LIMIT ?
        """
        with sqlite3.connect(self.db_path) as conn:
            leituras = conn.execute(query, (boia_id, horas)).fetchall()

        if not leituras:
            return {
                "risco": "INDISPONÍVEL",
                "cor": "amarelo",
                "titulo_status": "Sem Dados",
                "clorofila_atual": "--",
                "clorofila_status": "Indisponível",
                "clorofila_cor": "amarelo",
                "clorofila_data": "--",
                "turbidez_atual": "--",
                "turbidez_status": "Indisponível",
                "turbidez_cor": "amarelo",
                "turbidez_data": "--",
                "alerta_comunidade": "Dados de clorofila e turbidez indisponíveis no momento.",
                "ultima_leitura_ambiental": "--",
                "serie_horas": [],
                "serie_clorofila": [],
                "serie_turbidez": [],
            }

        leituras.reverse()
        chls = [(r[0], r[1]) for r in leituras if r[1] is not None]
        turbs = [(r[0], r[2]) for r in leituras if r[2] is not None]

        ultima_data_ambiental = _formatar_data_br(leituras[-1][0])
        clorofila_atual = chls[-1][1] if chls else None
        clorofila_data = _formatar_data_br(chls[-1][0]) if chls else "--"
        turbidez_atual = turbs[-1][1] if turbs else None
        turbidez_data = _formatar_data_br(turbs[-1][0]) if turbs else "--"

        chl_status, chl_cor = self._classificar_clorofila(clorofila_atual)
        turb_status, turb_cor = self._classificar_turbidez(turbidez_atual)

        if chl_cor == "vermelho" or turb_cor == "vermelho":
            risco, cor = "ALTO", "vermelho"
            titulo_status = "Água em Alerta"
            msg = "Concentração alta de microalgas ou água muito turva neste momento. Risco para mariscos e peixes."
        elif chl_cor == "amarelo" or turb_cor == "amarelo":
            risco, cor = "MODERADO", "amarelo"
            titulo_status = "Atenção na Água"
            msg = "Clorofila ou turbidez acima do ideal na leitura atual. Acompanhe a evolução."
        else:
            risco, cor = "BAIXO", "verde"
            titulo_status = "Água Saudável"
            msg = "Boa transparência e equilíbrio biológico no momento para a vida marinha e a pesca."

        return {
            "risco": risco,
            "cor": cor,
            "titulo_status": titulo_status,
            "clorofila_atual": round(clorofila_atual, 2) if clorofila_atual is not None else "--",
            "clorofila_status": chl_status,
            "clorofila_cor": chl_cor,
            "clorofila_data": clorofila_data,
            "turbidez_atual": round(turbidez_atual, 2) if turbidez_atual is not None else "--",
            "turbidez_status": turb_status,
            "turbidez_cor": turb_cor,
            "turbidez_data": turbidez_data,
            "alerta_comunidade": msg,
            "ultima_leitura_ambiental": ultima_data_ambiental,
            "serie_horas": [_formatar_hora_br(r[0]) for r in leituras],
            "serie_clorofila": [r[1] for r in leituras],
            "serie_turbidez": [r[2] for r in leituras],
        }
