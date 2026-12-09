#!/usr/bin/env python3
"""Cria/atualiza no ThingsBoard o dashboard "ColdTrace" e o perfil de dispositivo
"coldtrace" (com as regras de alarme, como campos calculados ALARM), associa o dispositivo a esse perfil e
exporta os dois JSONs para dashboard/ (para versionar e importar pela interface).

Idempotente: pode rodar quantas vezes quiser; o dashboard é sobrescrito.
    python scripts/dashboard.py

Os widgets partem da configuração padrão que o próprio servidor fornece para cada
tipo (system.time_series_chart, system.cards.value_card...), então o script
acompanha a versão do ThingsBoard em uso. Rode depois do provision.py.
"""
import copy
import json
import os
import sys
import uuid
import zlib

from tb import ThingsBoard, carregar_env

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
TITULO = "ColdTrace"
PERFIL = "coldtrace"
ALIAS_ID = "c01d7ace-0000-4000-8000-000000000001"   # fixo: o JSON exportado fica estável

VERMELHO, LARANJA, VERDE, CINZA, AZUL = "#D32F2F", "#F57C00", "#388E3C", "#757575", "#1976D2"


def novo_id(nome):
    """UUID determinístico por nome: reexecutar não muda os ids no JSON exportado."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "coldtrace/" + nome))


# ----------------------------------------------------------------------
# Widgets
# ----------------------------------------------------------------------
class Construtor:
    def __init__(self, tb):
        self.tb = tb
        self._padroes = {}
        self.widgets = {}
        self.layout = {}

    def padrao(self, fqn):
        if fqn not in self._padroes:
            r = self.tb.get("/api/widgetType", fqn="system." + fqn)
            if r.status_code != 200:
                sys.exit("Widget system.{} não encontrado nesta versão do ThingsBoard".format(fqn))
            d = r.json()["descriptor"]
            self._padroes[fqn] = (d["type"], json.loads(d["defaultConfig"]))
        tipo, cfg = self._padroes[fqn]
        return tipo, copy.deepcopy(cfg)

    def adicionar(self, nome, fqn, tipo, cfg, col, row, sx, sy):
        wid = novo_id(nome)
        self.widgets[wid] = {"id": wid, "typeFullFqn": "system." + fqn, "type": tipo,
                             "sizeX": sx, "sizeY": sy, "config": cfg}
        self.layout[wid] = {"sizeX": sx, "sizeY": sy, "col": col, "row": row}


def chave(nome, rotulo, cor=AZUL, units=None, decimals=None, settings=None, tipo="timeseries", pos=None):
    k = {"name": nome, "type": tipo, "label": rotulo, "color": cor, "settings": settings or {},
         "_hash": zlib.crc32((nome + rotulo).encode()) / 2 ** 32, "units": units, "decimals": decimals,
         "aggregationType": None, "funcBody": None, "usePostProcessing": None, "postFuncBody": None}
    if pos:
        k["usePostProcessing"] = True
        k["postFuncBody"] = pos
    return k


def fonte(chaves, latest=None):
    return {"type": "entity", "name": "", "entityAliasId": ALIAS_ID, "filterId": None,
            "dataKeys": chaves, "latestDataKeys": latest or [],
            "alarmFilterConfig": {"statusList": ["ACTIVE"]}}


def cor_funcao(corpo, padrao=CINZA):
    return {"type": "function", "color": padrao, "colorFunction": corpo}


COR_TIPO = ("if (value === 'VIOLACAO_REAL') return '%s';\n"
            "if (value === 'VIOLACAO_PREVISTA') return '%s';\n"
            "if (value === 'NORMAL') return '%s';\nreturn '%s';") % (VERMELHO, LARANJA, VERDE, CINZA)
COR_SEVERIDADE = ("if (value === 'GRAVE') return '%s';\n"
                  "if (value === 'MODERADA') return '%s';\nreturn '%s';") % (VERMELHO, LARANJA, CINZA)


def cartao(c, nome, key, rotulo, icone, col, row, units=None, decimals=None, cor_valor=None,
           texto=False, sx=4, sy=3):
    tipo, cfg = c.padrao("cards.value_card")
    cfg["datasources"] = [fonte([chave(key, rotulo, units=units, decimals=decimals)])]
    cfg["title"] = rotulo
    cfg["units"] = units or ""
    cfg["decimals"] = decimals if decimals is not None else 0
    s = cfg["settings"]
    s["icon"] = icone
    s["iconColor"] = {"type": "constant", "color": AZUL}
    s["valueColor"] = cor_valor or {"type": "constant", "color": "rgba(0, 0, 0, 0.87)"}
    if texto:
        s["valueFont"]["size"] = 22
    s["showDate"] = True
    s["dateFormat"] = {"format": None, "lastUpdateAgo": True, "custom": False}
    c.adicionar(nome, "cards.value_card", tipo, cfg, col, row, sx, sy)


def linha_cfg(base, espessura=2.0, tracejado=False, pontos=False, so_pontos=False):
    s = copy.deepcopy(base)
    s["type"] = "line"
    ls = s.setdefault("lineSettings", {})
    ls.update({"showLine": not so_pontos, "smooth": False, "lineType": "dashed" if tracejado else "solid",
               "lineWidth": espessura, "showPoints": pontos or so_pontos, "pointSize": 10 if so_pontos else 6,
               "showPointLabel": so_pontos, "pointLabelPosition": "top"})
    ls.setdefault("fillAreaSettings", {})["type"] = "none"
    return s


def limite(nome_attr=None, valor=None, cor=VERMELHO, units=""):
    t = {"yAxisId": "default", "units": units, "decimals": 2, "lineColor": cor, "lineType": "dashed",
         "lineWidth": 1.5, "startSymbol": "none", "startSymbolSize": 5, "endSymbol": "none",
         "endSymbolSize": 8, "showLabel": True, "labelPosition": "end",
         "labelFont": {"size": 11, "family": "Roboto", "weight": "500", "style": "normal"},
         "labelColor": cor}
    if nome_attr:
        t.update({"type": "latestKey", "latestKey": nome_attr, "latestKeyType": "attribute"})
    else:
        t.update({"type": "constant", "value": valor})
    return t


def grafico(c, nome, titulo, series, col, row, sx, sy, units="", limites=(), attrs=(), y_min=None):
    """series: lista de (key, rótulo, cor, decimals, estilo) com estilo em
    {'linha', 'tracejado', 'pontos'}."""
    tipo, cfg = c.padrao("time_series_chart")
    base = cfg["datasources"][0]["dataKeys"][0]["settings"]
    chaves = []
    for key, rotulo, cor, dec, estilo in series:
        st = linha_cfg(base, tracejado=estilo == "tracejado", so_pontos=estilo == "pontos")
        chaves.append(chave(key, rotulo, cor, units, dec, st))
    latest = [chave(a, a, CINZA, tipo="attribute", settings={"__thresholdKey": True}) for a in attrs]
    cfg["datasources"] = [fonte(chaves, latest)]
    cfg["title"] = titulo
    cfg["showTitle"] = True
    cfg["useDashboardTimewindow"] = True
    cfg["units"] = units
    s = cfg["settings"]
    s["thresholds"] = list(limites)
    s["dataZoom"] = True
    if "yAxes" in s and "default" in s["yAxes"]:
        s["yAxes"]["default"]["units"] = units
        s["yAxes"]["default"]["decimals"] = 1
        if y_min is not None:  # senão o eixo corta as linhas de limite abaixo dos dados
            # Como texto: o ThingsBoard 4.3 ignora o número 0 (testado), mas aceita "0"
            s["yAxes"]["default"]["min"] = str(y_min)
    s.setdefault("legendConfig", {}).update({"showMin": False, "showMax": False, "showAvg": False})
    c.adicionar(nome, "time_series_chart", tipo, cfg, col, row, sx, sy)


def tabela_impactos(c, col, row, sx, sy):
    tipo, cfg = c.padrao("cards.timeseries_table")
    estilo_sev = ("var cores = {GRAVE: '%s', MODERADA: '%s', LEVE: '%s'};\n"
                  "return cores[value] ? {color: '#fff', background: cores[value], fontWeight: 500} : {};"
                  ) % (VERMELHO, LARANJA, CINZA)
    sev = {"useCellStyleFunction": True, "cellStyleFunction": estilo_sev, "useCellContentFunction": False}
    cols = [chave("evento", "Evento"), chave("severidade", "Severidade", settings=sev),
            chave("altura_estimada_m", "Altura (m)", decimals=2), chave("queda_livre_ms", "Queda livre (ms)"),
            chave("pico_g", "Pico (g)", decimals=2), chave("saturado", "Saturou ±16 g"),
            chave("duracao_ms", "Duração choque (ms)"), chave("angulo_graus", "Ângulo (°)", decimals=1),
            chave("contador_quedas", "Nº quedas"), chave("alerta_impacto", "Alerta 4G")]
    cfg["datasources"] = [fonte(cols)]
    cfg["title"] = "Eventos de impacto (queda, batida, tombamento)"
    cfg["useDashboardTimewindow"] = True
    cfg["settings"].update({"showTimestamp": True, "dateFormat": {"format": "dd/MM/yyyy HH:mm:ss"},
                            "defaultPageSize": 10, "hideEmptyLines": True,
                            "enableSelectColumnDisplay": True})
    c.adicionar("tabela_impactos", "cards.timeseries_table", tipo, cfg, col, row, sx, sy)


def tabela_alarmes(c, col, row, sx, sy):
    tipo, cfg = c.padrao("alarm_widgets.alarms_table")
    cfg["title"] = "Alarmes (temperatura e impacto)"
    cfg["showTitle"] = True
    cfg["useDashboardTimewindow"] = False
    cfg["timewindow"] = {"realtime": {"interval": 1000, "timewindowMs": 7 * 86400000},
                         "aggregation": {"type": "NONE", "limit": 200}}
    cfg["alarmSource"] = {
        "type": "entity", "name": "alarms", "entityAliasId": ALIAS_ID, "filterId": None,
        "dataKeys": [chave("createdTime", "Criado em", tipo="alarm"), chave("type", "Alarme", tipo="alarm"),
                     chave("severity", "Severidade", tipo="alarm"), chave("status", "Status", tipo="alarm")]}
    cfg.setdefault("settings", {}).update({"alarmsTitle": "Alarmes", "enableSearch": True,
                                           "allowAcknowledgment": True, "allowClear": True,
                                           "displayDetails": True, "defaultSortOrder": "-createdTime"})
    cfg["alarmFilterConfig"] = {"statusList": [], "severityList": [], "typeList": [],
                                "searchPropagatedAlarms": False}
    c.adicionar("tabela_alarmes", "alarm_widgets.alarms_table", tipo, cfg, col, row, sx, sy)


def montar_dashboard(tb, nome_dispositivo):
    c = Construtor(tb)

    # --- Temperatura: linha de cartões ---
    cartao(c, "c_temp", "temp_atual", "Temperatura da carga", "thermostat", 0, 0, "°C", 1)
    cartao(c, "c_tipo", "tipo", "Status da temperatura", "fact_check", 4, 0,
           cor_valor=cor_funcao(COR_TIPO), texto=True)
    cartao(c, "c_ttv", "ttv_min", "Tempo até violar", "timer", 8, 0, "min", 1)
    cartao(c, "c_umid", "umidade", "Umidade (DHT22)", "water_drop", 12, 0, "%", 0)
    cartao(c, "c_orvalho", "ponto_orvalho", "Ponto de orvalho", "ac_unit", 16, 0, "°C", 1)
    cartao(c, "c_margem", "margem_condensacao", "Margem de condensação", "compare_arrows", 20, 0, "°C", 1)

    # --- Temperatura: gráficos + alarmes ---
    grafico(c, "g_temp", "Temperatura da carga e projeção (15 min)",
            [("temp_atual", "Temperatura", VERMELHO, 2, "linha"),
             ("temp_projetada", "Projetada", LARANJA, 2, "tracejado"),
             ("ponto_orvalho", "Ponto de orvalho", AZUL, 2, "linha")],
            0, 3, 16, 7, units="°C",
            limites=[limite("temp_min", cor=AZUL, units="°C"), limite("temp_max", units="°C")],
            attrs=["temp_min", "temp_max"])
    grafico(c, "g_umid", "Umidade relativa no compartimento",
            [("umidade", "Umidade", AZUL, 1, "linha")], 0, 10, 16, 5, units="%")
    tabela_alarmes(c, 16, 3, 8, 12)

    # --- Impacto: cartões ---
    cartao(c, "c_evento", "evento", "Último evento de impacto", "warning", 0, 15, texto=True, sx=6)
    cartao(c, "c_sev", "severidade", "Severidade do último evento", "report", 6, 15,
           cor_valor=cor_funcao(COR_SEVERIDADE), texto=True, sx=6)
    cartao(c, "c_quedas", "contador_quedas", "Quedas relevantes (≥ 0,3 m)", "south", 12, 15,
           decimals=0, sx=6)
    cartao(c, "c_altura", "altura_estimada_m", "Altura da última queda", "height", 18, 15, "m", 2, sx=6)

    # --- Impacto: gráficos ---
    grafico(c, "g_altura", "Altura estimada das quedas",
            [("altura_estimada_m", "Altura", LARANJA, 2, "pontos")], 0, 18, 12, 6, units="m",
            limites=[limite("altura_moderada_m", cor=LARANJA, units="m"),
                     limite("altura_grave_m", units="m")],
            attrs=["altura_moderada_m", "altura_grave_m"], y_min=0)
    grafico(c, "g_pico", "Pico de aceleração dos choques",
            [("pico_g", "Pico", VERMELHO, 2, "pontos")], 12, 18, 12, 6, units="g",
            limites=[limite(valor=3.0, cor=LARANJA, units="g"), limite("impacto_grave_g", units="g")],
            attrs=["impacto_grave_g"], y_min=0)

    # --- Impacto: tabela de eventos ---
    tabela_impactos(c, 0, 24, 24, 8)

    grid = {"backgroundColor": "#eeeeee", "color": "rgba(0,0,0,0.870588)", "columns": 24,
            "backgroundSizeMode": "100%", "autoFillHeight": False, "mobileAutoFillHeight": False,
            "mobileRowHeight": 70, "margin": 10, "outerMargin": True, "layoutType": "default"}
    return {
        "title": TITULO,
        "configuration": {
            "description": "ColdTrace: temperatura da carga com previsão de violação e detecção de impacto",
            "widgets": c.widgets,
            "states": {"default": {"name": TITULO, "root": True,
                                   "layouts": {"main": {"widgets": c.layout, "gridSettings": grid}}}},
            "entityAliases": {ALIAS_ID: {
                "id": ALIAS_ID, "alias": nome_dispositivo,
                "filter": {"type": "entityName", "resolveMultiple": False, "entityType": "DEVICE",
                           "entityNameFilter": nome_dispositivo}}},
            "filters": {},
            "timewindow": {"selectedTab": 0, "hideAggregation": False, "hideAggInterval": False,
                           "realtime": {"realtimeType": 0, "interval": 1000, "timewindowMs": 6 * 3600000},
                           "aggregation": {"type": "NONE", "limit": 25000}},
            "settings": {"stateControllerId": "entity", "showTitle": True, "showDashboardsSelect": True,
                         "showEntitiesSelect": False, "showDashboardTimewindow": True,
                         "showDashboardExport": True, "toolbarAlwaysOpen": True,
                         "titleColor": "rgba(0,0,0,0.870588)"},
        },
    }


# ----------------------------------------------------------------------
# Perfil de dispositivo e regras de alarme
# ----------------------------------------------------------------------
# No ThingsBoard 4.3 as regras de alarme são "campos calculados" do tipo ALARM,
# ligados ao perfil de dispositivo (o antigo profileData.alarms dependia do nó
# "device profile", que está obsoleto e não existe na cadeia raiz da 4.3).
# Formato: common/data/.../cf/configuration/AlarmCalculatedFieldConfiguration.java

def filtro(argumento, tipo_valor, operacao, valor):
    pred = {"type": tipo_valor, "operation": operacao, "value": {"staticValue": valor}}
    if tipo_valor == "STRING":
        pred["ignoreCase"] = False
    return {"argument": argumento, "valueType": tipo_valor, "predicates": [pred]}


def regra(filtros):
    return {"condition": {"type": "SIMPLE",
                          "expression": {"type": "SIMPLE", "operation": "AND", "filters": filtros}}}


def alarme(nome, severidade, criar, limpar=None):
    args = sorted({f["argument"] for f in criar + (limpar or [])})
    cfg = {"type": "ALARM",
           "arguments": {a: {"refEntityKey": {"key": a, "type": "TS_LATEST"}} for a in args},
           "createRules": {severidade: regra(criar)},
           "propagate": False, "propagateToOwner": False, "propagateToTenant": False}
    if limpar:
        cfg["clearRule"] = regra(limpar)
    return {"type": "ALARM", "name": nome, "configurationVersion": 0, "configuration": cfg}


def regras_alarme():
    s = lambda k, v, op="EQUAL": filtro(k, "STRING", op, v)
    b = lambda k, v: filtro(k, "BOOLEAN", "EQUAL", v)
    return [
        # Temperatura: abrem e fecham sozinhos conforme o "tipo" calculado pelo preditor
        alarme("Violação real de temperatura", "CRITICAL",
               [s("tipo", "VIOLACAO_REAL")], [s("tipo", "VIOLACAO_REAL", "NOT_EQUAL")]),
        alarme("Violação prevista de temperatura", "WARNING",
               [s("tipo", "VIOLACAO_PREVISTA")], [s("tipo", "VIOLACAO_PREVISTA", "NOT_EQUAL")]),
        alarme("Risco de condensação", "MINOR",
               [b("risco_condensacao", True)], [b("risco_condensacao", False)]),
        # Impacto: sem regra de limpeza. Ficam ativos até o operador inspecionar a caixa
        # e limpar o alarme no dashboard.
        alarme("Queda grave (≥ 1 m)", "MAJOR", [s("evento", "QUEDA"), b("alerta_impacto", True)]),
        alarme("Impacto grave (≥ 10 g)", "MAJOR", [s("evento", "IMPACTO"), b("alerta_impacto", True)]),
        alarme("Tombamento", "MAJOR", [s("evento", "TOMBAMENTO")]),
        alarme("Limite de quedas da OMS", "CRITICAL", [s("evento", "LIMITE_QUEDAS")]),
    ]


def garantir_perfil(tb):
    r = tb.get("/api/deviceProfileInfos", pageSize=100, page=0, textSearch=PERFIL)
    existente = next((p for p in r.json().get("data", []) if p["name"] == PERFIL), None)
    if existente:
        perfil = tb.get("/api/deviceProfile/" + existente["id"]["id"]).json()
    else:
        perfil = {"name": PERFIL, "type": "DEFAULT", "transportType": "DEFAULT",
                  "provisionType": "DISABLED", "default": False,
                  "description": "Nó ColdTrace (ESP32-C3 + 4G): temperatura e impacto",
                  "profileData": {"configuration": {"type": "DEFAULT"},
                                  "transportConfiguration": {"type": "DEFAULT"},
                                  "provisionConfiguration": {"type": "DISABLED"}}}
    perfil["profileData"]["alarms"] = None   # formato antigo, ignorado na 4.3
    r = tb.post("/api/deviceProfile", json=perfil)
    if r.status_code != 200:
        sys.exit("Falha ao salvar o perfil '{}': HTTP {} {}".format(PERFIL, r.status_code, r.text[:300]))
    print("Perfil '{}' {}.".format(PERFIL, "atualizado" if existente else "criado"))
    return r.json()


def garantir_alarmes(tb, perfil_id):
    """Cria ou atualiza (pelo nome) os campos calculados ALARM do perfil."""
    url = "/api/DEVICE_PROFILE/{}/calculatedFields".format(perfil_id)
    atuais = {cf["name"]: cf for cf in tb.get(url, pageSize=100, page=0, type="ALARM").json().get("data", [])}
    salvos = []
    for cf in regras_alarme():
        cf["entityId"] = {"entityType": "DEVICE_PROFILE", "id": perfil_id}
        if cf["name"] in atuais:
            cf["id"] = atuais[cf["name"]]["id"]
            cf["version"] = atuais[cf["name"]].get("version")
        r = tb.post("/api/calculatedField", json=cf)
        if r.status_code != 200:
            sys.exit("Falha ao salvar o alarme '{}': HTTP {} {}".format(cf["name"], r.status_code, r.text[:300]))
        salvos.append(r.json())
    print("{} regras de alarme no perfil '{}' ({} novas).".format(
        len(salvos), PERFIL, sum(1 for cf in salvos if cf["name"] not in atuais)))
    return salvos


def main():
    carregar_env()
    e = os.environ.get
    tb = ThingsBoard(e("TB_URL", "http://localhost:8080"),
                     e("TB_USER", "tenant@thingsboard.org"), e("TB_PASSWORD", "tenant"))
    nome = e("DEVICE_NAME", "coldtrace-001")
    dispositivo = tb.buscar_dispositivo(nome)
    if dispositivo is None:
        sys.exit("Dispositivo '{}' não existe. Rode antes: python scripts/provision.py".format(nome))

    # 1) Perfil com alarmes, e o dispositivo passa a usá-lo
    perfil = garantir_perfil(tb)
    if dispositivo["deviceProfileId"]["id"] != perfil["id"]["id"]:
        dispositivo["deviceProfileId"] = perfil["id"]
        dispositivo.pop("type", None)
        r = tb.post("/api/device", json=dispositivo)
        if r.status_code != 200:
            sys.exit("Falha ao trocar o perfil do dispositivo: HTTP {} {}".format(r.status_code, r.text[:300]))
        print("Dispositivo '{}' agora usa o perfil '{}'.".format(nome, PERFIL))
    alarmes = garantir_alarmes(tb, perfil["id"]["id"])

    # 2) Dashboard (sobrescreve se já existir um com o mesmo título)
    dash = montar_dashboard(tb, nome)
    r = tb.get("/api/tenant/dashboards", pageSize=100, page=0, textSearch=TITULO)
    existente = next((d for d in r.json().get("data", []) if d["title"] == TITULO), None)
    if existente:
        atual = tb.get("/api/dashboard/" + existente["id"]["id"]).json()
        dash["id"] = atual["id"]
        dash["version"] = atual.get("version")
    r = tb.post("/api/dashboard", json=dash)
    if r.status_code != 200:
        sys.exit("Falha ao salvar o dashboard: HTTP {} {}".format(r.status_code, r.text[:300]))
    salvo = r.json()
    print("Dashboard '{}' {} ({} widgets).".format(TITULO, "atualizado" if existente else "criado",
                                                 len(dash["configuration"]["widgets"])))

    # 3) Exporta para o git (sem ids/metadados do servidor, que mudam a cada instância)
    pasta = os.path.join(RAIZ, "dashboard")
    exp_dash = {k: v for k, v in salvo.items() if k in ("title", "configuration")}
    exp_perfil = {k: v for k, v in tb.get("/api/deviceProfile/" + perfil["id"]["id"]).json().items()
                  if k in ("name", "description", "type", "transportType", "provisionType", "profileData")}
    exp_perfil["alarmRules"] = [{k: v for k, v in cf.items() if k in ("name", "type", "configuration")}
                                for cf in alarmes]
    for arq, obj in (("coldtrace_dashboard.json", exp_dash), ("device_profile.json", exp_perfil)):
        with open(os.path.join(pasta, arq), "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, ensure_ascii=False)
            f.write("\n")
    print("Exportado: dashboard/coldtrace_dashboard.json e dashboard/device_profile.json")
    print("\nAbrir: {}/dashboards/{}".format(e("TB_URL", "http://localhost:8080"), salvo["id"]["id"]))


if __name__ == "__main__":
    main()
