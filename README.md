# Oceano Alerta

Aplicação web em Python + Flask para monitoramento oceanográfico em tempo real da boia **SiMCosta RJ-4 (Ponta D'Areia / Niterói)** — com suporte à **RJ-3 (Baía de Guanabara)** — voltada ao apoio à pesca artesanal e à qualidade da água (**ODS 14 — Vida na Água**, Atividade Extensionista II UNINTER).

## Parâmetros Monitorados (Tempo Real)
* **Temperatura da Água (CTD — °C)** e **Salinidade (psu)**: alimentam os cards individuais e o **Semáforo de Pesca (0 a 10)**.
* **Clorofila (µg/L)** e **Turbidez (NTU)**: alimentam os cards individuais e a avaliação de **Qualidade da Água**.

## Arquitetura e Padrões de Projeto
* **Proxy (`core/proxy.py`):** controle de cache com TTL de 5 minutos e sincronização automática em segundo plano.
* **Adapter (`core/adapter.py`):** normalização de payloads JSON da API SiMCosta (`oceanic_data`) e importação de arquivos `.csv`.
* **Persistência (`core/database.py`):** armazenamento local em SQLite3.
* **Análise (`core/analysis.py`):** cálculo em tempo real do índice de pesca, classificação dos 4 parâmetros e séries temporais para os gráficos empilhados.

## Execução Local
```powershell
.\.venv\Scripts\python.exe app.py