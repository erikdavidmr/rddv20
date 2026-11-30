# Corrección de redondeo F4 y repetición del lote +5%

**Resultado: diferencia corregida, 20/20 casos de navegador coincidentes y precios originales restaurados.** Desplegado `pos_price_checker_calculator` 20.0.1.1.1, commit de código `7fa589f13823f3e94903e50cd626cbf5d4b4ac79`.

El caso que fallaba —PALCOR granel, 107.75/kg y 250 g— ahora muestra **29.10 tanto en F4 como en el ticket**, en Regular, Mayoreo y L1 PDVS.

## Cambio y regresiones

Se centralizó el cálculo de cotización, inversión de presupuesto, consulta inicial, pesos rápidos y presentaciones hermanas con el pipeline contable nativo: preparar líneas base, añadir impuestos, redondear bases/impuestos y generar el resumen. Se conserva el redondeo inicial del precio unitario con Product Price y se utiliza compañía, moneda e impuestos/posición fiscal del cálculo.

La configuración fiscal no cambió. La compañía 6 conserva `round_globally`. Las pruebas incluyen también `round_per_line` en fixtures que se revierten.

Se reprodujo el error antes de corregir: el fixture literal 107.75×0.25 esperaba 29.10 y la versión anterior devolvía 29.09. Las regresiones usan ahora el pipeline contable del POS como oráculo, en lugar de repetir `compute_all`.

**Siete grupos ORM aprobados** sobre la versión instalada, incluidos 190 casos de cantidad, 40 pesos rápidos y 240 presupuestos contrastados con 13,240 cantidades posibles, posición fiscal, entradas inválidas, ambas políticas de redondeo y el centavo de PALCOR. Se agregó el presupuesto con salto de tramo. Los fixtures de escritura se revirtieron; las demás comprobaciones usaron transacciones de solo lectura. **Once pruebas de interfaz aprobadas.** La revisión de código no dejó hallazgos bloqueantes.

## Lote aplicado desde navegador

Se tomó una instantánea nueva, se abrió el asistente y se seleccionaron exactamente los cuatro productos 5862/5863/5864/5865 y sus 30 tramos. Se revisó cada precio de vista previa contra `precio_original × 1.05`, con redondeo a centavos. La vista previa no modificó precios. Se pulsó Aplicar y se confirmaron los 30 precios esperados y la sincronización de sus 30 reglas; las demás reglas permanecieron iguales, sin duplicar productos en tarjeta.

Después se cargó el POS actualizado en caja 53/sesión 30. Se verificaron F4 y la inserción en un ticket vacío para cada producto y tarifa: Regular 69, tarjeta 73, Mayoreo 70, tarjeta 74 y L1 PDVS 95. Tarjeta se activó con el conmutador del POS; no se procesaron pagos ni solicitudes a terminal.

Importes con los **precios temporales del aumento**, impuestos incluidos. En todos los casos F4 y ticket coincidieron:

| Piloto | Cantidad (kg o paquetes) | Regular efectivo | Regular tarjeta | Mayoreo efectivo | Mayoreo tarjeta | L1 efectivo |
|---|---:|---:|---:|---:|---:|---:|
| PILOT-GOMLN-GNL | 0.25 | $29.92 | $30.52 | $29.92 | $30.52 | $29.92 |
| PILOT-GOMLN-PAQ | 3 | $287.19 | $292.93 | $331.39 | $338.03 | $239.34 |
| PILOT-PALCOR-GNL | 0.25 | $29.10 | $29.68 | $29.10 | $29.68 | $29.10 |
| PILOT-PALCOR-PAQ | 3 | $290.50 | $296.30 | $261.63 | $266.88 | $232.73 |

También se comprobó el presupuesto real de PALCOR en la interfaz:

| Presupuesto | Cantidad F4 | Total F4 | Restante |
|---|---:|---:|---:|
| $29.09 | 0.187 kg | $29.01 | $0.08 |
| $29.10 | 0.250 kg | $29.10 | $0.00 |

La diferencia de cantidad responde al escalón: antes de 250 g rige $143.66/kg; desde 250 g,107.75/kg. El ensayo inicial de presupuesto asumía una tarifa plana; se ajustó a los tramos reales y se agregó la regresión correspondiente. Las repeticiones partieron siempre de los precios originales y no acumularon aumentos. El ticket de 250 g también se insertó desde el presupuesto $29.10 y coincidió.

## Restauración y disponibilidad

Al salir de la prueba se restauraron los 30 tramos y sus reglas con la precisión histórica completa, además de los precios originales de catálogo. La restauración se hizo desde la instantánea original. Los costos y la configuración de caja permanecieron iguales.

Una conexión posterior de solo lectura confirmó reglas, tramos, costos, catálogo y configuración exactos frente a la instantánea, **260 comparaciones de precio sin diferencias** y cero órdenes de prueba. **Veinte cotizaciones HTTP posteriores** confirmaron los precios unitarios originales en las cinco listas. El navegador de prueba se cerró, sus borradores locales se descartaron y se retiró el asistente temporal propio.

Servicio `running healthy`. Respaldo PostgreSQL previo al despliegue: `/opt/sayrax/instances/rddv20v1/backups/pre-f4-rounding-20261130T024823Z.dump`. Log: `/opt/sayrax/instances/rddv20v1/backups/update-f4-rounding-20261130T024823Z.log`.

## Evidencia y alcance

Evidencia local en `/home/erik/OdooProyectos/Odoo20e/docs/correccion_redondeo_f4_5/`: `red.log`, `candidate.log`, `installed_full.log`, `tiered_budget.log`, `frontend.log` y `deploy.log`. Evidencia de negocio en `lote5/`: `snapshot.json`, `preview.json`, `applied.json`, `results.json`, `budget_ui.json`, `browser.log`, `restore.log`, `final_verify.log`, `restored_quotes.json`, `restored_http.log` y capturas.

Las capturas y logs están en `/home/erik/OdooProyectos/Odoo20e/docs/correccion_redondeo_f4_5/`, junto a su informe local.

La cobertura de navegador usa tickets de una sola línea. Las cotizaciones independientes no representan el incremento marginal de un pedido existente: con redondeo global, el POS agrega bases/impuestos de todas sus líneas y puede distribuir centavos entre ellas. Se conserva ese comportamiento nativo.
