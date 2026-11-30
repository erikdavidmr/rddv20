# Corrección del redondeo F4 frente al POS

1. Cambiar el oráculo de regresiones para usar el pipeline contable nativo que refleja el POS. Reproducir el caso 107.75/kg a 250 g = 29.10 y presupuestos 29.09/29.10, con fixtures de rollback y ambas políticas de redondeo.
2. Centralizar los totales de F4 (cotización, inversión de presupuesto, consulta inicial, pesos rápidos y presentaciones hermanas) con prepare/add/round/summary de account.tax. Conservar el redondeo del precio unitario Product Price y el contexto fiscal/compañía. No cambiar configuración fiscal ni tocar Odoo base.
3. Probar candidato sin cambiar trabajadores web, revisar y desplegar solo pos_price_checker_calculator con respaldo.
4. Tomar instantánea nueva y repetir el asistente +5% exclusivamente para los cuatro pilotos/30 tramos, revisar/aplicar y comparar 20 tickets con F4 en las cinco listas. Registrar también presupuesto en el caso límite.
5. Restaurar precios completos, catálogo y costos originales, verificar 260 precios y consultas posteriores, descartar borradores y documentar evidencia.
