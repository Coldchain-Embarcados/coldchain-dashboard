# Dashboard

O dashboard "ColdTrace" e as regras de alarme são criados por script. Nada precisa ser montado à mão:

```bash
python scripts/provision.py    # dispositivo + atributos (limites)
python scripts/dashboard.py    # perfil "coldtrace", 7 alarmes, dashboard; exporta os JSONs desta pasta
```

O script é idempotente: rodar de novo sobrescreve o dashboard e atualiza os alarmes pelo nome, sem duplicar.
Para mudar o layout, edite `scripts/dashboard.py` e rode de novo. Se editar na interface, a próxima execução do
script desfaz a edição.

| Arquivo | O que é |
|---|---|
| `coldtrace_dashboard.json` | dashboard exportado. Também dá para importar pela interface (*Dashboards → + → Importar*) |
| `device_profile.json` | perfil `coldtrace`; em `alarmRules`, as regras de alarme (campos calculados do tipo ALARM) |

Testado no ThingsBoard CE 4.3.1.9, com o simulador. Os widgets partem da configuração padrão que o próprio
servidor fornece para cada tipo, então outra versão 4.x deve funcionar, mas confira.

## O que tem no dashboard

Janela padrão: tempo real, últimas 6 horas, sem agregação (eventos de impacto são pontuais).

**Temperatura**
- Cartões: temperatura da carga, status (`tipo`, colorido), tempo até violar, umidade, ponto de orvalho, margem
  de condensação. Cada cartão mostra há quanto tempo o valor chegou. `ttv_min` e `temp_projetada` só são enviados
  com a janela cheia, então o cartão pode mostrar um valor antigo: confira o horário.
- Gráfico: temperatura, temperatura projetada (15 min) e ponto de orvalho, com linhas de limite nos atributos
  `temp_min`/`temp_max`.
- Gráfico de umidade.

**Impacto** (campos explicados em [`../docs/payload.md`](../docs/payload.md))
- Cartões: último evento, severidade (colorida), quedas relevantes (≥ 0,305 m) e altura da última queda.
- Gráfico de altura das quedas, com linhas nos atributos `altura_moderada_m` (0,305 m) e `altura_grave_m` (1 m).
- Gráfico de pico dos choques, com linhas em 3 g (limiar de choque) e no atributo `impacto_grave_g` (10 g).
- Tabela com todos os eventos e seus campos, com a severidade colorida.

**Alarmes**: tabela dos últimos 7 dias, com botões para reconhecer e limpar.

Os limites vêm dos atributos do servidor que o `provision.py` grava a partir do `.env`. Mantenha-os iguais ao
`config.py` do firmware.

Para ver todos os tipos de evento rapidamente, rode o simulador com mais incidentes e um limite de quedas baixo:
`python simulator/simulator.py --prob-impacto 0.3 --max-quedas 5`.

## Alarmes

No ThingsBoard 4.3, as regras de alarme são **campos calculados do tipo ALARM** ligados ao perfil de dispositivo
(na interface: *Perfis → Perfis de dispositivo → coldtrace*, ou *Campos calculados*). As antigas "regras de alarme
do perfil" dependiam do nó *device profile*, que está obsoleto e não faz parte da cadeia raiz da 4.3.

| Alarme | Severidade | Abre quando | Fecha |
|---|---|---|---|
| Violação real de temperatura | Crítico | `tipo` = `VIOLACAO_REAL` | sozinho, quando `tipo` muda |
| Violação prevista de temperatura | Aviso | `tipo` = `VIOLACAO_PREVISTA` | sozinho, quando `tipo` muda |
| Risco de condensação | Menor | `risco_condensacao` = verdadeiro | sozinho, quando fica falso |
| Queda grave (≥ 1 m) | Maior | `evento` = `QUEDA` e `alerta_impacto` = verdadeiro | operador |
| Impacto grave (≥ 10 g) | Maior | `evento` = `IMPACTO` e `alerta_impacto` = verdadeiro | operador |
| Tombamento | Maior | `evento` = `TOMBAMENTO` | operador |
| Limite de quedas da OMS | Crítico | `evento` = `LIMITE_QUEDAS` | operador |

Os alarmes de impacto não fecham sozinhos: significam "inspecionar a caixa", e o operador os limpa depois da
inspeção. É o que a especificação chama de "o dashboard dispara o alerta ao operador". Notificação por e-mail é
opcional e exige configurar o servidor SMTP do ThingsBoard.

Todos foram testados enviando eventos ao dispositivo: os graves abriram alarme, o impacto moderado não abriu, e a
violação real fechou sozinha quando a temperatura voltou ao normal. "Violação prevista" e "Risco de condensação"
usam o mesmo mecanismo, mas não foram disparados no teste.

## Exportação CSV

Pelo script `scripts/export_csv.py` (README da raiz). A tabela de eventos também tem botão de exportação no
cabeçalho, se a sua instalação mostrar.
