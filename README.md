# coldchain-dashboard

Servidor + dashboard do **ColdTrace** (monitoramento de cadeia de frio com previsão de violação na borda).
Complementa o firmware em [`coldchain-predict`](../coldchain-predict). Aqui ficam: ThingsBoard CE em Docker,
um **simulador do nó sensor** (para desenvolver o dashboard sem o hardware), scripts de provisionamento e
exportação em **CSV**, e o contrato de telemetria entre firmware e servidor.

```
firmware (ESP32-C3 + A7608SA 4G)  ──HTTP POST JSON──▶  ThingsBoard  ──▶  dashboard / alarmes / CSV
        ▲ mesmo formato ▼
simulador (simulator/)  ─────────────────────────────┘
```

## Subir o ambiente

Requisitos: Docker com Compose e Python 3.10+. O ThingsBoard + PostgreSQL pedem ~4 GB de RAM.

```bash
cp .env.example .env

# 1) Instalação do banco — só na primeira vez (LOAD_DEMO cria o usuário tenant@thingsboard.org)
docker compose run --rm -e INSTALL_TB=true -e LOAD_DEMO=true thingsboard-ce

# 2) Subir (a primeira inicialização leva 1–2 min)
docker compose up -d
docker compose logs -f thingsboard-ce        # espere "Started ThingsboardServerApplication"

# 3) Criar o dispositivo "coldtrace-001" com o token do .env
pip install -r scripts/requirements.txt
python scripts/provision.py

# 4) Dados sintéticos chegando (histórico de 120 amostras + tempo real a cada 10 s)
docker compose --profile sim up -d --build
```

Abra http://localhost:8080 — login `tenant@thingsboard.org` / `tenant` (troque a senha antes de expor
o servidor na internet). Depois monte o dashboard seguindo [`dashboard/README.md`](dashboard/README.md).

## Simulador

`simulator/simulator.py` gera um cenário que se repete: temperatura estável (~4 °C) → aquecimento →
**violação prevista** → **violação real** → resfriamento, com umidade, ponto de orvalho, margem de condensação e eventos
aleatórios de impacto (queda, impacto, tombamento). Reproduz a regra do projeto: as amostras ficam em
buffer e só são enviadas quando há alerta (ou em lote, com `--batch`).

```bash
cd simulator && pip install -r requirements.txt
python simulator.py --dry-run --count 5 --interval 0        # só imprime o JSON
python simulator.py --backfill 120 --interval 10            # envia ao localhost:8080
python simulator.py --cenario normal --sem-impactos         # sem alertas
python simulator.py --batch 6 --interval 2                  # lotes de 6 amostras, alerta descarrega na hora
```

`simulator/predictor.py` é uma **cópia** de `coldchain-predict/core/predictor.py`, então `tipo`, `alerta` e
`ttv_min` simulados saem do mesmo algoritmo do firmware. Se o preditor mudar lá, recopie aqui.

## Exportar CSV

```bash
python scripts/export_csv.py                       # últimas 24 h  -> exports/coldtrace-001_<data>.csv
python scripts/export_csv.py --last 6h
python scripts/export_csv.py --start 2026-12-01 --end 2026-12-02 --out exports/teste.csv
```

Uma linha por instante, uma coluna por variável, com `ts_ms` e a data/hora em horário de Recife.
O script usa a REST API, então não depende de a edição Community ter ou não o botão de exportação nos widgets.

## Estrutura

| Caminho                   | O que é                                                            |
| ------------------------- | ------------------------------------------------------------------- |
| `docker-compose.yml`    | ThingsBoard CE + PostgreSQL (+ simulador com `--profile sim`)     |
| `.env.example`          | versão do TB, token e nome do dispositivo, faixa de temperatura    |
| `simulator/`            | nó sensor falso (Dockerfile incluído)                             |
| `scripts/provision.py`  | cria o dispositivo e grava `temp_min`/`temp_max` como atributos |
| `scripts/export_csv.py` | exportação de telemetria para CSV                                 |
| `docs/payload.md`       | **contrato de telemetria** firmware ↔ servidor               |
| `dashboard/`            | guia do dashboard e, depois de montado, o JSON exportado            |

## Ligar o hardware de verdade

O A7608SA precisa alcançar o servidor pela internet: `localhost` não serve. Para a demo, suba isto numa VM
com IP público (ou use um túnel como Cloudflare Tunnel/ngrok) e aponte o firmware para
`http://<host>:8080/api/v1/<DEVICE_TOKEN>/telemetry`. Detalhes e armadilhas no `docs/payload.md`.

## Limitações conhecidas

- O simulador e os scripts foram testados contra um servidor falso que imita a API do ThingsBoard. **O
  ThingsBoard em si não foi executado** na montagem deste repositório; o primeiro `docker compose up`
  é o teste real. Se algo na API divergir, os pontos de ajuste são `scripts/provision.py` e `scripts/export_csv.py`.
- O dashboard e as regras de alarme ainda são montados na interface (passo a passo em `dashboard/README.md`).
- Credenciais padrão e HTTP sem TLS servem apenas para desenvolvimento.
