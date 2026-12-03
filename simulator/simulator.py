#!/usr/bin/env python3
"""Simulador do nó ColdTrace: gera telemetria sintética e envia ao ThingsBoard
pela HTTP Device API, no mesmo formato que o firmware (coldchain-predict) enviará.

    POST {TB_URL}/api/v1/{DEVICE_TOKEN}/telemetry
    [{"ts": <epoch ms>, "values": {...}}, ...]

O cálculo de tipo/alerta/TTV usa predictor.py, que é uma CÓPIA de
coldchain-predict/core/predictor.py (mantenha em sincronia).

Imita a regra de negócio do projeto: as amostras ficam em buffer e só são
enviadas em lote (--batch); se houver alerta de temperatura ou evento grave de
impacto, o buffer é descarregado na hora ("liga o rádio").

Exemplos:
    python simulator.py --dry-run --count 40          # só imprime, não envia
    python simulator.py --backfill 120 --interval 5   # histórico + tempo real
"""
import argparse
import json
import os
import random
import sys
import time

import requests

from predictor import ColdChainPredictor


# --------------------------------------------------------------------------
# Geração dos dados
# --------------------------------------------------------------------------
class CenarioTemperatura:
    """Temperatura da carga, uma amostra por chamada.

    "normal": fica em ~4 °C.
    "ciclo" : estável -> aquece até violar a faixa -> resfria -> repete.
    """

    def __init__(self, nome, rng, t_min, t_max):
        self.nome = nome
        self.rng = rng
        self.t_max = t_max
        self.temp = (t_min + t_max) / 2.0 - 1.0   # 4 °C na faixa 2–8
        self.base = self.temp
        self.fase = "ESTAVEL"
        self.contador = 0

    def proxima(self):
        r = self.rng
        if self.nome == "normal":
            return round(self.base + r.uniform(-0.1, 0.1), 2)

        self.contador += 1
        if self.fase == "ESTAVEL":
            self.temp = self.base + r.uniform(-0.05, 0.05)
            if self.contador >= 25:
                self.fase, self.contador = "AQUECENDO", 0
        elif self.fase == "AQUECENDO":
            self.temp += 0.35 + r.uniform(-0.03, 0.03)
            if self.temp > self.t_max + 0.6:
                self.fase, self.contador = "RESFRIANDO", 0
        else:  # RESFRIANDO
            self.temp -= 0.5 + r.uniform(-0.05, 0.05)
            if self.temp <= self.base + 0.2:
                self.fase, self.contador = "ESTAVEL", 0
        return round(self.temp, 2)


def gerar_evento_impacto(rng):
    """Evento no formato de core/impact.py (campos principais)."""
    sorteio = rng.random()
    if sorteio < 0.45:
        altura = round(rng.uniform(0.1, 1.6), 2)
        sev = "GRAVE" if altura >= 1.0 else ("MODERADA" if altura >= 0.4 else "LEVE")
        return {"evento": "QUEDA", "severidade": sev, "alerta_impacto": sev == "GRAVE",
                "altura_estimada_m": altura, "pico_g": round(rng.uniform(2, 16), 2)}
    if sorteio < 0.90:
        pico = round(rng.uniform(2, 16), 2)
        sev = "GRAVE" if pico >= 8 else "MODERADA"
        return {"evento": "IMPACTO", "severidade": sev, "alerta_impacto": sev == "GRAVE",
                "pico_g": pico}
    return {"evento": "TOMBAMENTO", "severidade": "GRAVE", "alerta_impacto": True,
            "angulo_graus": round(rng.uniform(50, 110), 1)}


class NoSimulado:
    def __init__(self, args):
        self.rng = random.Random(args.seed)
        self.args = args
        self.cenario = CenarioTemperatura(args.cenario, self.rng, args.temp_min, args.temp_max)
        self.predictor = ColdChainPredictor(
            t_min=args.temp_min, t_max=args.temp_max, window_size=args.window,
            sample_interval_min=args.step_min, alert_horizon_min=args.horizon)
        self.umidade = 65.0
        self.temp_amb = 28.0

    def amostra(self, ts_ms):
        """Devolve (lista de pontos {"ts","values"}, precisa_enviar_agora)."""
        temp = self.cenario.proxima()
        self.predictor.adicionar_leitura(temp)
        res = self.predictor.avaliacao()

        self.umidade = min(85.0, max(45.0, self.umidade + self.rng.uniform(-0.6, 0.6)))
        self.temp_amb = min(36.0, max(22.0, self.temp_amb + self.rng.uniform(-0.2, 0.2)))

        values = {
            "temp_atual": temp,
            "tipo": res.get("tipo", res.get("status")),
            "alerta": bool(res.get("alerta", False)),
            "temp_projetada": res.get("temp_projetada"),
            "taxa_variacao_min": res.get("taxa_variacao_min"),
            "ttv_min": res.get("ttv_min"),
            "umidade": round(self.umidade, 1),
            "temp_ambiente": round(self.temp_amb, 1),
        }
        pontos = [{"ts": ts_ms, "values": {k: v for k, v in values.items() if v is not None}}]
        enviar_agora = values["alerta"]

        if self.args.impactos and self.rng.random() < self.args.prob_impacto:
            ev = gerar_evento_impacto(self.rng)
            pontos.append({"ts": ts_ms, "values": ev})
            enviar_agora = enviar_agora or ev["alerta_impacto"]
        return pontos, enviar_agora


# --------------------------------------------------------------------------
# Envio
# --------------------------------------------------------------------------
class Emissor:
    def __init__(self, url, token, dry_run):
        self.endpoint = "{}/api/v1/{}/telemetry".format(url.rstrip("/"), token)
        self.dry_run = dry_run
        self.buffer = []          # pontos ainda não entregues (como o buffer offline)

    def adicionar(self, pontos):
        self.buffer.extend(pontos)

    def descarregar(self, motivo):
        if not self.buffer:
            return
        if self.dry_run:
            print("[dry-run] ({}) {} ponto(s):".format(motivo, len(self.buffer)))
            print(json.dumps(self.buffer, ensure_ascii=False))
            self.buffer = []
            return
        try:
            resp = requests.post(self.endpoint, json=self.buffer, timeout=10)
            if resp.status_code == 200:
                print("[ok] ({}) {} ponto(s) enviados".format(motivo, len(self.buffer)))
                self.buffer = []
            else:
                print("[erro] HTTP {} {} — mantendo {} ponto(s) no buffer".format(
                    resp.status_code, resp.text[:120], len(self.buffer)))
        except requests.RequestException as e:
            print("[offline] {} — mantendo {} ponto(s) no buffer".format(e, len(self.buffer)))


# --------------------------------------------------------------------------
def parse_args():
    env = os.environ.get
    p = argparse.ArgumentParser(description="Simulador de nó ColdTrace -> ThingsBoard")
    p.add_argument("--url", default=env("TB_URL", "http://localhost:8080"))
    p.add_argument("--token", default=env("DEVICE_TOKEN", "COLDTRACE_DEMO_TOKEN"))
    p.add_argument("--interval", type=float, default=5.0, help="segundos reais entre amostras")
    p.add_argument("--step-min", type=float, default=1.0,
                   help="minutos de dinâmica térmica que cada amostra representa (usado no TTV)")
    p.add_argument("--batch", type=int, default=1,
                   help="amostras acumuladas por envio (alerta/evento grave descarrega na hora)")
    p.add_argument("--backfill", type=int, default=0,
                   help="N amostras passadas (espaçadas de --step-min) enviadas de uma vez no início")
    p.add_argument("--count", type=int, default=0, help="para após N amostras ao vivo (0 = infinito)")
    p.add_argument("--cenario", choices=["ciclo", "normal"], default="ciclo")
    p.add_argument("--sem-impactos", dest="impactos", action="store_false")
    p.add_argument("--prob-impacto", type=float, default=0.03, help="chance de evento por amostra")
    p.add_argument("--temp-min", type=float, default=float(env("TEMP_MIN", 2.0)))
    p.add_argument("--temp-max", type=float, default=float(env("TEMP_MAX", 8.0)))
    p.add_argument("--window", type=int, default=10)
    p.add_argument("--horizon", type=float, default=15.0, help="antecedência do alerta (min)")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--dry-run", action="store_true", help="imprime o JSON em vez de enviar")
    return p.parse_args()


def main():
    args = parse_args()
    no = NoSimulado(args)
    emissor = Emissor(args.url, args.token, args.dry_run)
    print("Destino: {}".format(emissor.endpoint if not args.dry_run else "(dry-run)"))

    agora_ms = int(time.time() * 1000)
    passo_ms = int(args.step_min * 60 * 1000)

    # Histórico: amostras no passado, enviadas em blocos (como o buffer após ficar sem sinal)
    for i in range(args.backfill):
        ts = agora_ms - (args.backfill - i) * passo_ms
        pontos, _ = no.amostra(ts)
        emissor.adicionar(pontos)
        if len(emissor.buffer) >= 100:
            emissor.descarregar("backfill")
    emissor.descarregar("backfill")

    # Tempo real
    n = 0
    try:
        while args.count == 0 or n < args.count:
            n += 1
            pontos, urgente = no.amostra(int(time.time() * 1000))
            emissor.adicionar(pontos)
            amostras_no_buffer = sum(1 for p in emissor.buffer if "temp_atual" in p["values"])
            if urgente:
                emissor.descarregar("ALERTA")
            elif amostras_no_buffer >= args.batch:
                emissor.descarregar("lote")
            if args.count == 0 or n < args.count:
                time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nInterrompido.")
    emissor.descarregar("final")


if __name__ == "__main__":
    sys.exit(main())
