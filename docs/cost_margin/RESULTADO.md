# Listas por costo estándar y margen — 9 de diciembre de 2026

Fórmula histórica O18: precio = costo / (1 - margen / 100). Las reglas propiedad de los tramos pasan a markup sobre standard_price, conservando margen completo y sin recargos ni redondeos fijos. El margen guardado es la referencia; editar precio calcula un margen nuevo. El campo current_price muestra el precio actual editable, mientras price conserva la referencia capturada. El lote utiliza current_price y rechaza vistas previas obsoletas cuando cambia costo/precio.

Se evita la sustitución por PUC únicamente para reglas vinculadas a tramos. La lógica antigua sigue en rdd_module para reglas ajenas; no se afirma haber retirado todo PUC del sistema. Se conserva precisión en costo y porcentaje equivalente para no perder centavos en la conversión.

Validación en rddv20v1_tiers_test: 3 escenarios nuevos, 20 regresiones de tramos adaptadas al comportamiento dinámico y 7 del wizard, todos aprobados. La prueba nueva compara 260 cotizaciones antes/después de convertir, conserva reglas tarjeta, verifica costo aumentado en QA, sincronización que conserva margen, lote sobre precio vigente y rechazo por costo cambiado. Toda modificación de prueba se revierte. No se realizaron cobros ni pruebas de costo en la base principal.

Por debajo del primer umbral existente sigue aplicando la regla de respaldo nativa; no se crean umbrales nuevos. La ficha list_price es una referencia de catálogo, no el origen de las reglas por costo. Refrescar el POS después de cambios de configuración/costos para no trabajar con datos locales anteriores.

PUC está implementado dentro de rdd_module, junto con seguridad de cajas/sucursales, horarios y personalizaciones. El wizard depende de rdd_module. No desinstalar rdd_module para retirar PUC: se requiere separar o retirar expresamente campos, grupos, vistas, carga POS y overrides antiguos, tras inventariar reglas ajenas que lo usen. No se desinstaló ningún módulo.

## Despliegue

Código f08383e publicado y aplicado mediante git pull; módulo 20.0.1.4.0. Respaldo de PostgreSQL/filestore con catálogos verificados: /opt/sayrax/backups/rddv20v1/wizard-margin-20261209T231939Z.

La instancia tenía 29 tramos (PALCOR paquete tenía cinco), no los 30 históricos; no se recreó el faltante. Se convirtieron esos 29 conservando IDs. Las 260 cotizaciones originales difieren como máximo en precisión de coma flotante (<1e-7); costos, catálogo, reglas de tarjeta y reglas ajenas iguales a instantánea. No se hicieron cambios temporales de costo en la base principal. No hay módulos instalados cuyo nombre contenga puc; dependencia instalada de rdd_module: rdd_pricelist_wizard.
