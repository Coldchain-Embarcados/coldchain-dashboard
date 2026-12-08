# Contrato de telemetria (proposta v0)

Este é o formato que o firmware deve enviar e que o simulador já envia. É uma **proposta**: os nomes dos
campos foram alinhados ao CSV do `core/storage.py` e aos eventos do `core/impact.py`, e podem mudar. Se
mudarem, atualize `simulator/simulator.py` e este arquivo juntos.

## Endpoint

```
POST http(s)://<host>:8080/api/v1/<DEVICE_TOKEN>/telemetry
Content-Type: application/json
```

O corpo é uma **lista** de pontos. Isso casa com o buffer offline: o nó acumula leituras sem sinal e,
quando liga o 4G, descarrega tudo em um único POST, cada ponto com o seu horário de medição.

```json
[
  {"ts": 1795889912000,
   "values": {"temp_atual": 7.4, "tipo": "VIOLACAO_PREVISTA", "alerta": true,
              "temp_projetada": 9.8, "taxa_variacao_min": 0.35, "ttv_min": 1.7,
              "umidade": 81.0, "ponto_orvalho": 1.0, "margem_condensacao": 3.0, "risco_condensacao": false, "troca_ar": false}},
  {"ts": 1795889912000,
   "values": {"evento": "QUEDA", "severidade": "GRAVE", "alerta_impacto": true,
              "altura_estimada_m": 1.2, "pico_g": 9.4}}
]
```

`ts` é **epoch em milissegundos (UTC)**. Sem `ts`, o ThingsBoard usa a hora em que o dado chegou, o que
estragaria o histórico de dados que ficaram em buffer.

## Campos

| Campo | Tipo | Origem no firmware | Observação |
|---|---|---|---|
| `temp_atual` | número (°C) | `predictor` → `temp_atual` (DS18B20) | temperatura da carga |
| `tipo` | texto | `predictor` → `tipo` | `NORMAL`, `COLETANDO_JANELA`, `VIOLACAO_PREVISTA`, `VIOLACAO_REAL` |
| `alerta` | booleano | `predictor` → `alerta` | verdadeiro = ligar o rádio |
| `temp_projetada` | número (°C) | `predictor` | temperatura em `ALERT_HORIZON_MIN` min; só existe com a janela cheia |
| `taxa_variacao_min` | número (°C/min) | `predictor` | só com a janela cheia |
| `ttv_min` | número (min) | `predictor` | tempo até violar; omitir se `None` |
| `umidade` | número (%) | DHT22 | umidade relativa do ar dentro do compartimento (a temperatura do DHT22 não é enviada) |
| `ponto_orvalho` | número (°C) | `predictor` → `ponto_orvalho` | Magnus, com a temperatura da carga (DS18B20) e a `umidade` do DHT22; ausente se não houver leitura válida de umidade |
| `margem_condensacao` | número (°C) | `predictor` → `margem_condensacao` | `temp_atual` − `ponto_orvalho`. Quanto menor, mais perto de condensar na carga; ≤ 0 = ar saturado junto à carga. Só registrado, não altera o alerta |
| `risco_condensacao` | booleano | `predictor` → `risco_condensacao` | verdadeiro quando `margem_condensacao` ≤ `CONDENSATION_MARGIN_C` (padrão 1,0 °C; calibrar no hardware) |
| `troca_ar` | booleano | `predictor` → `troca_ar` | verdadeiro quando o ponto de orvalho saltou mais que `DEWPOINT_JUMP_C` (porta aberta/troca de ar); o preditor descarta o histórico antigo da janela |
| `evento` | texto | `impact` → `tipo` | `QUEDA`, `IMPACTO`, `TOMBAMENTO`, `LIMITE_QUEDAS` |
| `severidade` | texto | `impact` | `LEVE`, `MODERADA`, `GRAVE` |
| `alerta_impacto` | booleano | `impact` → `alerta` | o `impact.py` chama de `alerta`; renomeado aqui para não colidir com o da temperatura |
| `altura_estimada_m`, `pico_g`, `angulo_graus` | número | `impact` | conforme o tipo de evento |

Regras: **não envie `null`** (omita a chave) e mande eventos de impacto como pontos separados, com o mesmo `ts`
da leitura mais próxima.

## Pontos de atenção para o firmware

1. **Época do MicroPython.** No ESP32, `time.mktime()` conta desde **2000-01-01**, não 1970. Para chegar ao
   `ts` do ThingsBoard: `(time.mktime(tupla) + 946684800) * 1000`. Hoje o `ler_timestamp()` devolve texto
   `"YYYY-MM-DD HH:MM:SS"`; precisa virar número antes de enviar. Decidam também se o RTC fica em UTC
   (recomendado) ou em horário local.
2. **HTTP no A7608SA.** O módulo tem pilha HTTP/HTTPS por comandos AT, então um POST com o JSON acima basta.
   Confira no manual de comandos AT da SIMCom a sequência exata (init → URL → cabeçalho → corpo → ação).
3. **Tamanho do lote.** Cada ponto tem ~150–250 bytes. Descarregue o buffer em blocos de algumas dezenas de pontos
   por POST para não estourar a RAM do ESP32-C3 nem o limite do módulo.
4. **Token na URL.** Em HTTP puro o token trafega em claro. Para além da bancada, ponha o servidor atrás de
   HTTPS (proxy reverso) e use a URL `https://`.
