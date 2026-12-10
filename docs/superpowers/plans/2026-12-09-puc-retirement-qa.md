# Separación y retirada de PUC, solo QA

Autorización: separar rdd_puc_retirement, instalar y desinstalar en clon; no tocar base principal ni su checkout. Scripts abortan salvo base explícita rddv20v1_tiers_test. No hacer git pull en servidor principal.

1. Respaldar clon y registrar cotizaciones piloto, PUC por compañía, permisos y documentos existentes.
2. Etapa A: rdd_module original + módulo temporal con mismos campos y nuevos XMLID; copiar recursos PUC, desactivar sus crons nuevos. Instalar exclusivamente en clon. Transferir XMLID de vistas, grupo, privilegio, categoría y crons a módulo temporal conservando registros e identidades; retirar duplicados sin borrar referencias útiles. Registrar propiedad de campos compartida y valores iguales.
3. Etapa B: retirar código PUC de rdd_module, incluidos loaders y JavaScript. Actualizar solo ese módulo en clon; comprobar que el temporal conserva campos y XMLID, que no se perdieron datos y que permanecen permisos ajenos.
4. Desinstalar únicamente rdd_puc_retirement en clon, verificar que rdd_module, wizard y POS permanecen instalados, campos y tareas PUC ausentes. No borrar productos ni asientos.
5. Validar cotizaciones, F4 por cantidad/presupuesto, impuestos de tickets y +2% heredado. Distinguir comprobaciones ORM/JS de pruebas de interfaz y cobros reales. Registrar diferencias de reglas antiguas por eliminación deliberada del reemplazo PUC.
6. Guardar evidencia y límites. No desplegar fuera del clon, no confirmar cambios en la base principal.
