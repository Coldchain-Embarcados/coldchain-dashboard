#!/usr/bin/env python3
"""Cria (se não existir) o dispositivo do nó ColdTrace no ThingsBoard, com o
access token definido no .env, e grava a faixa de temperatura como atributos
do servidor (temp_min / temp_max) para o dashboard e as regras de alarme usarem.

Idempotente: pode rodar quantas vezes quiser.
    python scripts/provision.py
"""
import os
import sys

from tb import ThingsBoard, carregar_env


def main():
    carregar_env()
    e = os.environ.get
    tb = ThingsBoard(e("TB_URL", "http://localhost:8080"),
                     e("TB_USER", "tenant@thingsboard.org"), 
                     e("TB_PASSWORD", "tenant"))
    nome = e("DEVICE_NAME", "coldtrace-001")
    token = e("DEVICE_TOKEN", "COLDTRACE_DEMO_TOKEN")

    dispositivo = tb.buscar_dispositivo(nome)
    if dispositivo is None:
        r = tb.post("/api/device", json={"name": nome, "type": "default"}, accessToken=token)
        if r.status_code != 200:
            sys.exit("Falha ao criar dispositivo: HTTP {} {}".format(r.status_code, r.text[:200]))
        dispositivo = r.json()
        print("Dispositivo '{}' criado.".format(nome))
    else:
        print("Dispositivo '{}' já existe.".format(nome))

    device_id = dispositivo["id"]["id"]
    cred = tb.get("/api/device/{}/credentials".format(device_id)).json()
    print("Access token: {}".format(cred["credentialsId"]))
    if cred["credentialsId"] != token:
        print("AVISO: o token do dispositivo difere do DEVICE_TOKEN do .env. "
              "Atualize o .env (ou o firmware) com o valor acima.")

    attrs = {"temp_min": float(e("TEMP_MIN", 2.0)), "temp_max": float(e("TEMP_MAX", 8.0))}
    r = tb.post("/api/plugins/telemetry/DEVICE/{}/attributes/SERVER_SCOPE".format(device_id),
                json=attrs)
    print("Atributos {}: HTTP {}".format(attrs, r.status_code))

    print("\nEndpoint de telemetria (o que o firmware/4G deve usar):")
    print("  POST {}/api/v1/{}/telemetry".format(e("TB_URL", "http://localhost:8080"),
                                                 cred["credentialsId"]))


if __name__ == "__main__":
    main()
