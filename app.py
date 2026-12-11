import os
import threading
import time
from datetime import datetime, timedelta, timezone
from flask import Flask, jsonify, render_template, request

from core.adapter import SimcostaAdapter
from core.analysis import AnalisadorAmbiental, AnalisadorPesca
from core.database import DBManager
from core.proxy import SimcostaAPI, SimcostaProxy

BOIA_ID = "RJ-4"
INTERVALO_ATUALIZACAO_SEG = 300  # 5 minutos
DB_PATH = "data/oceano_alerta.db"
FUSO_BRASILIA = timezone(timedelta(hours=-3))

app = Flask(__name__)
proxy = SimcostaProxy(ttl_segundos=INTERVALO_ATUALIZACAO_SEG)
sync_lock = threading.Lock()
_agendador_iniciado = False


def inicializar_banco():
    db = DBManager(DB_PATH)
    db.criar_tabelas()
    info = SimcostaAPI.BOIAS[BOIA_ID]
    db.cadastrar_boia(BOIA_ID, info["nome"], info["lat"], info["lon"])
    carregados = db.carregar_seed_se_vazio(BOIA_ID)
    if carregados:
        print(f"[Seed] {carregados} leituras históricas iniciais carregadas para {BOIA_ID}.")
    db.fechar_conexao()


def sincronizar_boia(forcar=False):
    """Coleta, normaliza e grava no SQLite apenas dados reais da boia RJ-4."""
    with sync_lock:
        dados_brutos, origem, consultado_epoch = proxy.obter_dados_boia(BOIA_ID, forcar=forcar)
        dados_limpos = SimcostaAdapter.normalizar_json(dados_brutos) if dados_brutos else []

        registros = [
            (
                BOIA_ID,
                item["data_hora"],
                item["temperatura"],
                item["salinidade"],
                item["clorofila"],
                item["turbidez"],
                item["flag_validacao"],
            )
            for item in dados_limpos
        ]

        db = DBManager(DB_PATH)
        novos = db.inserir_leituras_em_lote(BOIA_ID, registros) if registros else 0
        resumo = db.obter_resumo_boia(BOIA_ID)
        db.fechar_conexao()

        hora_agora = datetime.now(FUSO_BRASILIA).strftime("%H:%M:%S")
        print(
            f"[Sync {hora_agora} BRT] Boia {BOIA_ID} ({origem}) -> "
            f"+{novos} novas | Total: {resumo['total_leituras']} | "
            f"Última medição: {_formatar_data_br(resumo['ultima_leitura_boia'])}"
        )

        return origem, consultado_epoch, novos, resumo


def loop_atualizacao_automatica():
    """Rotina em segundo plano que atualiza a boia RJ-4 a cada 5 minutos."""
    print(f"[Auto-Sync] Agendador ativo para {BOIA_ID}: atualização a cada {INTERVALO_ATUALIZACAO_SEG // 60} minutos.")
    while True:
        time.sleep(INTERVALO_ATUALIZACAO_SEG)
        try:
            sincronizar_boia(forcar=True)
        except Exception as erro:
            print(f"[Auto-Sync] Erro ao atualizar boia {BOIA_ID}: {erro}")


def iniciar_agendador():
    global _agendador_iniciado
    if _agendador_iniciado:
        return
    _agendador_iniciado = True
    thread = threading.Thread(target=loop_atualizacao_automatica, daemon=True)
    thread.start()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/boletim")
def api_boletim():
    forcar = request.args.get("forcar", "0") == "1"
    origem, consultado_epoch, novos, resumo = sincronizar_boia(forcar=forcar)
    return jsonify(_montar_resposta(origem, consultado_epoch, novos, resumo))


@app.route("/api/importar-csv", methods=["POST"])
def api_importar_csv():
    arquivo = request.files.get("arquivo")
    if not arquivo:
        return jsonify({"erro": "Nenhum arquivo CSV enviado."}), 400

    conteudo = arquivo.read().decode("utf-8", errors="ignore")
    dados_limpos = SimcostaAdapter.normalizar_csv(conteudo)
    if not dados_limpos:
        return jsonify({"erro": "Não foi possível identificar medições válidas no CSV."}), 400

    registros = [
        (
            BOIA_ID,
            item["data_hora"],
            item["temperatura"],
            item["salinidade"],
            item["clorofila"],
            item["turbidez"],
            item["flag_validacao"],
        )
        for item in dados_limpos
    ]

    with sync_lock:
        db = DBManager(DB_PATH)
        novos = db.inserir_leituras_em_lote(BOIA_ID, registros)
        resumo = db.obter_resumo_boia(BOIA_ID)
        db.fechar_conexao()

    agora_epoch = time.time()
    return jsonify(
        _montar_resposta(
            f"CSV SiMCosta ({len(dados_limpos)} linhas lidas)",
            agora_epoch,
            novos,
            resumo,
        )
    )


def _formatar_data_br(data_iso):
    if not data_iso or data_iso == "--":
        return "--"
    texto = str(data_iso).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt_utc = datetime.strptime(texto[:19], fmt).replace(tzinfo=timezone.utc)
            return dt_utc.astimezone(FUSO_BRASILIA).strftime("%d/%m/%Y %H:%M")
        except ValueError:
            continue
    return texto


def _montar_resposta(origem, consultado_epoch, novos, resumo):
    info = SimcostaAPI.BOIAS[BOIA_ID]
    dt_consulta = datetime.fromtimestamp(consultado_epoch, tz=FUSO_BRASILIA)

    return {
        "boia_id": BOIA_ID,
        "boia_nome": info["nome"],
        "origem_dados": origem,
        "atualizado_em": dt_consulta.strftime("%d/%m/%Y %H:%M:%S"),
        "consultado_epoch_ms": int(consultado_epoch * 1000),
        "intervalo_segundos": INTERVALO_ATUALIZACAO_SEG,
        "ultima_leitura_boia": _formatar_data_br(resumo["ultima_leitura_boia"]),
        "novos_registros": novos,
        "total_registros": resumo["total_leituras"],
        "pesca": AnalisadorPesca(DB_PATH).gerar_boletim(BOIA_ID),
        "ambiental": AnalisadorAmbiental(DB_PATH).gerar_alerta(BOIA_ID),
    }


inicializar_banco()
if os.environ.get("FLASK_DEBUG", "0") != "1" or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
    iniciar_agendador()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
