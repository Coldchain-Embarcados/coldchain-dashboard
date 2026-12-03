"""Cliente mínimo da REST API do ThingsBoard (login + requisições autenticadas)."""
import os
import sys

import requests


def carregar_env(caminho=None):
    """Lê o .env da raiz do repositório (sem depender de python-dotenv).
    Variáveis já definidas no ambiente têm prioridade."""
    caminho = caminho or os.path.join(os.path.dirname(__file__), "..", ".env")
    if not os.path.exists(caminho):
        return
    with open(caminho, encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            k, v = linha.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


class ThingsBoard:
    def __init__(self, url, usuario, senha):
        self.url = url.rstrip("/")
        try:
            r = requests.post(self.url + "/api/auth/login",
                              json={"username": usuario, "password": senha}, timeout=15)
        except requests.RequestException as e:
            sys.exit("Não consegui falar com {}: {}\n"
                     "O ThingsBoard já subiu? (docker compose logs -f thingsboard-ce)".format(self.url, e))
        if r.status_code != 200:
            sys.exit("Login falhou (HTTP {}). Confira TB_USER/TB_PASSWORD no .env. "
                     "Usuário tenant@thingsboard.org só existe com LOAD_DEMO=true.".format(r.status_code))
        self.headers = {"X-Authorization": "Bearer " + r.json()["token"]}

    def get(self, caminho, **params):
        return requests.get(self.url + caminho, headers=self.headers, params=params, timeout=60)

    def post(self, caminho, json=None, **params):
        return requests.post(self.url + caminho, headers=self.headers, json=json,
                             params=params, timeout=60)

    def buscar_dispositivo(self, nome):
        """Retorna o dict do dispositivo ou None."""
        r = self.get("/api/tenant/devices", deviceName=nome)
        return r.json() if r.status_code == 200 else None
