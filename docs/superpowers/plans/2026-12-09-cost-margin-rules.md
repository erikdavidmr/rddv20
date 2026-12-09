# Reglas por costo y margen

Alcance: reglas propiedad de los tramos y cuatro pilotos; no convertir reglas ajenas ni listas tarjeta. Fórmula O18: costo / (1 - margen/100).

1. Regresión roja: cotizaciones antes/después, costo +10% con rollback, herencia tarjeta, sincronización idempotente y lote tras cambio de costo.
2. Conservar margen completo en tramo; precio actual editable calculado desde costo. Guardar precio obtiene margen equivalente. Reglas nativas markup sobre standard_price, sin redondeo/recargo fijo. Mantener precisión de descuentos y markup para evitar pérdida histórica de centavos.
3. Usar precio actual en tabla, referencia de ficha y lote; detectar costo cambiado después de vista previa.
4. QA: actualizar únicamente clon, importar si faltan tramos, ejecutar nuevas pruebas y regresiones de wizard y tramos.
5. Documentar límites (costo cero, catálogo, refresco POS); respaldar antes de conversión piloto autorizada. No alterar costos ni ventas para pruebas en base principal.
