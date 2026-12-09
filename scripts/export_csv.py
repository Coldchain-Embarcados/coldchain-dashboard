#!/usr/bin/env python3
"""Exporta a telemetria de um dispositivo para CSV pela REST API do ThingsBoard.
Funciona independente de a exportação de widget existir na edição Community.

    python scripts/export_csv.py                       # últimas 24 h
    python scripts/export_csv.py --last 6h
    python scripts/export_csv.py --start 2026-12-01 --end 2026-12-02 --out exports/teste.csv
    python scripts/export_csv.py --keys temp_atual,umidade,alerta
"""
import argparse
import csv
import os
import re
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from tb import ThingsBoard, carregar_env

CHAVES_PADRAO = ("temp_atual,temp_projetada,taxa_variacao_min,ttv_min,tipo,alerta,"
                 "umidade,ponto_orvalho,margem_condensacao,risco_condensacao,troca_ar,evento,severidade,alerta_impacto,"
                 "altura_estimada_m,queda_livre_ms,pico_g,saturado,duracao_ms,angulo_graus,contador_quedas,limite_quedas")
FUSO = ZoneInfo("America/Recife")


def para_ms(texto):
    """'2026-12-01' ou '2026-12-01T14:30' (horário de Recife) -> epoch ms."""
    dt = datetime.fromisoformat(texto)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=FUSO)
    return int(dt.timestamp() * 1000)


def duracao_ms(texto):
    m = re.fullmatch(r"(\d+)\s*([mhd])", texto)
    if not m:
        sys.exit("--last deve ser como 30m, 6h ou 2d")
    return int(m.group(1)) * {"m": 60, "h": 3600, "d": 86400}[m.group(2)] * 1000


def main():
    carregar_env()
    e = os.environ.get
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--last", default="24h", help="janela até agora (ex.: 30m, 6h, 2d)")
    p.add_argument("--start", help="início (ISO, horário de Recife); sobrepõe --last")
    p.add_argument("--end", help="fim (ISO, horário de Recife); padrão = agora")
    p.add_argument("--keys", default=CHAVES_PADRAO)
    p.add_argument("--device", default=e("DEVICE_NAME", "coldtrace-001"))
    p.add_argument("--out", default=None)
    a = p.parse_args()

    fim = para_ms(a.end) if a.end else int(time.time() * 1000)
    inicio = para_ms(a.start) if a.start else fim - duracao_ms(a.last)

    tb = ThingsBoard(e("TB_URL", "http://localhost:8080"),
                     e("TB_USER", "tenant@thingsboard.org"), e("TB_PASSWORD", "tenant"))
    dispositivo = tb.buscar_dispositivo(a.device)
    if dispositivo is None:
        sys.exit("Dispositivo '{}' não encontrado. Rode scripts/provision.py.".format(a.device))

    r = tb.get("/api/plugins/telemetry/DEVICE/{}/values/timeseries".format(dispositivo["id"]["id"]),
               keys=a.keys, startTs=inicio, endTs=fim, limit=100000,
               orderBy="ASC", agg="NONE", useStrictDataTypes="false")
    if r.status_code != 200:
        sys.exit("Falha ao ler telemetria: HTTP {} {}".format(r.status_code, r.text[:200]))
    dados = r.json()          # {chave: [{"ts":..., "value":"..."}]}

    # Pivota: uma linha por timestamp, uma coluna por chave
    colunas = [k for k in a.keys.split(",") if k in dados]
    linhas = {}
    for chave in colunas:
        for ponto in dados[chave]:
            linhas.setdefault(ponto["ts"], {})[chave] = ponto["value"]
    if not linhas:
        sys.exit("Nenhum dado no intervalo. O simulador está rodando?")

    saida = a.out or os.path.join(os.path.dirname(__file__), "..", "exports",
                                  "{}_{}.csv".format(a.device, datetime.now(FUSO).strftime("%Y%m%d_%H%M%S")))
    with open(saida, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts_ms", "data_hora_recife"] + colunas)
        for ts in sorted(linhas):
            hora = datetime.fromtimestamp(ts / 1000, tz=timezone.utc).astimezone(FUSO)
            w.writerow([ts, hora.strftime("%Y-%m-%d %H:%M:%S")] + [linhas[ts].get(c, "") for c in colunas])
    print("{} linhas -> {}".format(len(linhas), os.path.abspath(saida)))


if __name__ == "__main__":
    main()
