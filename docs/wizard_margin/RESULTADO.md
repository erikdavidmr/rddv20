# Precio o margen del asistente — 9 de diciembre de 2026

## Cambio

Repositorio rddv20_repo; módulo rdd_pricelist_wizard 20.0.1.3.0. Validación inicial en rddv20v1_tiers_test y posterior despliegue autorizado en rddv20v1_20; ver comprobación final al pie.

La fórmula fue contrastada con rddv18/rdd_module/models/pricelist.py: O18 obtiene un incremento equivalente mediante (100 / (1 - margen / 100)) - 100. Aplicado al costo equivale a precio = costo / (1 - margen / 100). La inversa es margen = (precio - costo) / precio * 100.

Se retiró widget percentage: los valores ya estaban en puntos porcentuales y el widget volvía a multiplicarlos por cien. Los porcentajes se muestran como Float de dos decimales con símbolo %. Un selector precio/margen determina el campo editable y el resultado calculado en regular, mayoreo y promoción. Onchange y normalización create/write/aplicar cubren interfaz y RPC. Se rechazan margen >=100, valores no finitos y cálculo por margen sin costo positivo. Márgenes negativos son posibles, con aviso para el precio regular bajo costo.

UX: tres pasos visibles, costo/unidad, modo de captura y listas destino; mayoreo opcional desactivado inicialmente; promoción sin suposición de miércoles; instrucciones, ejemplo 80/20/100 y advertencia sobre ficha, destinos y reglas fijas. Se actualizó la guía HTML. Las cuatro capturas existentes se conservan como referencia del diseño anterior y están identificadas como tales.

## Pruebas

- Ejecución inicial: seis casos fallaron por ausencia de modo de captura y doble escala en vista. Evidencia red.log.
- Resultado final: siete pruebas nuevas aprobadas en Odoo real del clon. Incluyen cuatro pilotos, 32 comparaciones con fórmula histórica para márgenes 0/6/10/12/15/20/30/-10, ida/vuelta, onchange, regular/mayoreo/promoción, aplicación a tramos y herencia de tarjeta, entradas inválidas y estructura de vista. Evidencia green.log.
- Veinte regresiones anteriores de tramos aprobadas. Evidencia tiers.log.
- Importación en dry-run: 260 precios efectivos sin diferencias; 30 tramos y reglas, costos y catálogo conservados. Evidencia pilots.log.
- Cada prueba revierte su transacción. No se confirmaron cambios de precios de los pilotos ni se procesaron cobros o envíos de correo.
- XML aceptado durante actualización del clon; compilación Python y git diff --check correctos.

Ejemplo de QA a margen 20%: GOMLN (costo 63.3166666667) produce 79.15 en precisión de precio configurada; PALCOR (costo 61.59) produce 76.99. Paquete y granel se validaron por separado con los costos presentes en la copia, sin certificar la valoración AVCO real del inventario.

## Alcance y límites

El margen calcula y guarda precio fijo al aplicar. No se implementó el compromiso independiente de restaurar listas dinámicas dependientes del costo. No se alteraron impuestos ni la política de redondeo fiscal del POS. La edición de tramos fraccionales continúa en la tabla de tramos; el asistente regular aplica desde cantidad 1 y mayoreo desde cantidad mayor que 1.

La prueba visual en navegador no pudo iniciarse: Chrome DevTools del IDE busca /opt/google/chrome/chrome, inexistente. Se consultó al usuario el uso del Chromium de pruebas conforme a la instrucción del skill. No se afirma validación visual, capturas nuevas ni aceptación UX de usuario. La validación actual de interfaz es de XML/estructura/onchange del servidor.

## Despliegue autorizado posterior

Código 111b7fe publicado en GitHub y aplicado con git pull en rddv20v1. Se actualizó únicamente rdd_pricelist_wizard a 20.0.1.3.0 y se reinició el servicio. Respaldo previo de PostgreSQL y filestore con catálogos verificados: /opt/sayrax/backups/rddv20v1/wizard-margin-20261209T193713Z.

Comprobación ORM de solo lectura sobre rddv20v1_20: vista nueva instalada, sin widget percentage; cálculo por margen y precio sobre pseudorregistros de los cuatro pilotos; 260 precios, reglas, costos y catálogo idénticos a la instantánea anterior. No se guardaron wizards ni precios. El usuario realizará la aceptación visual en https://rddv20v1.sayrax.com/ desde ficha de producto → Asignar a Listas de Precios, con compañía San Juan seleccionada. Detalles en deployment.json.
