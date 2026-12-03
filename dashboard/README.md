# Dashboard

O dashboard é montado na interface do ThingsBoard e depois **exportado como JSON para esta pasta**, para
entrar no git e poder ser reimportado em outra instância. Os nomes das telas mudam um pouco entre versões do
ThingsBoard; os passos abaixo dão a ideia, não o caminho exato de cada clique.

Pré-requisito: ambiente no ar, `provision.py` executado e o simulador mandando dados (ver README da raiz).

## 1. Dashboard mínimo (MVP)

Crie um dashboard "ColdTrace" e adicione, apontando para o dispositivo `coldtrace-001`:

| Widget | Chaves | Para que serve |
|---|---|---|
| Gráfico de série temporal | `temp_atual`, `temp_projetada` | histórico; marque 2 °C e 8 °C como linhas de limite |
| Cartões de último valor | `temp_atual`, `umidade`, `ttv_min`, `tipo` | situação atual |
| Tabela de série temporal | `evento`, `severidade`, `altura_estimada_m`, `pico_g`, `angulo_graus` | eventos de impacto |
| Tabela de alarmes | — | violações previstas/reais e impactos graves (depende do passo 2) |

Dica: a faixa da carga está nos atributos do servidor `temp_min` e `temp_max` (gravados pelo `provision.py`);
dá para usá-los nas linhas de limite em vez de números fixos.

## 2. Alarmes

Em *Perfis de dispositivo → perfil do dispositivo → Regras de alarme*, crie:

| Alarme | Severidade | Condição |
|---|---|---|
| Violação real de temperatura | Crítico | `temp_atual` > `temp_max` ou < `temp_min` (ou `tipo` = `VIOLACAO_REAL`) |
| Violação prevista | Aviso | `alerta` = verdadeiro e `tipo` = `VIOLACAO_PREVISTA` |
| Impacto grave | Maior | `alerta_impacto` = verdadeiro |

É o que a especificação chama de "o dashboard dispara o alerta ao operador". Notificação por e-mail é opcional
e exige configurar o servidor SMTP do ThingsBoard.

## 3. Exportação CSV

Duas vias, use a que funcionar:

- Pelo widget (tabela de série temporal): botão de exportação de dados no cabeçalho do widget. Confirme na sua
  instalação se ele aparece na edição Community.
- Pelo script `scripts/export_csv.py`, que não depende disso (documentado no README da raiz).

## 4. Versionar

Quando o dashboard estiver razoável: lista de dashboards → ícone de exportar → salve como
`dashboard/coldtrace_dashboard.json` e faça commit. Faça o mesmo com o perfil de dispositivo (regras de alarme),
em `dashboard/device_profile.json`.
