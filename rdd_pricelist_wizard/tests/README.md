# Validación de tramos

`python3 /tmp/tier_regression.py` ejecuta las regresiones de `tier_regression.py` en la base clonada `rddv20v1_tiers_test`. Todo se revierte después de cada prueba, incluso cambios temporales al piloto PALCOR. Antes se debe actualizar el módulo en el clon para crear modelos, columnas y vistas.

`TIERS_ADDONS=/tmp/tier_candidate` permite anteponer un addon candidato al namespace de Odoo. `TIERS_DB` permite elegir explícitamente otra base. No se ejecutan crons ni se inicia HTTP durante la actualización del clon.

`python3 /tmp/import_pilots.py` prueba la importación de reglas de los cuatro pilotos nuevos, conserva IDs/precios/costos y compara 260 precios antes/después. Por defecto revierte. `--apply` confirma solo tras verificar todos los invariantes. Ejecutar con `TIERS_DB=rddv20v1_20` exclusivamente para la importación autorizada en la instancia de pruebas.
