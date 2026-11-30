# Tramos de precios: ejecución y validación

Las cinco fases de `plan_tramos_precios_codex.md` quedaron implementadas, publicadas en main y desplegadas en `rddv20v1_20`. Módulo `rdd_pricelist_wizard`, versión 20.0.1.2.0. Commits de código: `c4f4a76` y `ceffd8b`.

- Modelo `rdd.product.price.tier`, matriz en ficha, costo estándar de la compañía y margen sobre venta. Importación conserva precisión histórica de precios. Cantidades con tres decimales, incluidos 0.001 kg.
- CRUD sincroniza reglas nativas identificadas por su tramo propietario. Se mantienen reglas ajenas y se rechazan colisiones ambiguas. Cada registro representa un umbral y lista base, no cada cantidad posible. Tarjeta conserva herencia; no se duplican reglas por producto en las 2.0.
- Marca opcional y mantenimiento masivo por productos, categoría/subcategorías o marca, compañía y listas. Vista previa obligatoria, redondeo y rechazo de cambios posteriores. No se aplicaron aumentos reales.
- El asistente anterior ahora escribe en la matriz y calcula costo/margen con standard_price. Esto no retira PUC del motor de otros módulos ni valida movimientos AVCO.

## Verificación

**20 pruebas ORM aprobadas** en el clon `rddv20v1_tiers_test`, con rollback después de cada caso. Cubren4 escalones 1/5/10/20 y tarjeta +2%; CRUD; importación idempotente; reglas ajenas; duplicados; costos por compañía; permisos; moneda; copia de producto; recuperación de regla eliminada; gramaje; y vista previa, aplicación y conflictos de mantenimiento masivo. El caso4 escalones también se ejecutó temporalmente sobre PALCOR piloto y se revirtió.

**30 tramos importados y vinculados a las 30 reglas existentes**, sin alterar sus IDs, precios, costos ni el catálogo. Se compararon 260 precios antes/después en las 5 listas:

| Producto | ID | Tramos |
|---|---:|---:|
| PILOT-GOMLN-GNL | 5862 | 9 |
| PILOT-GOMLN-PAQ | 5863 | 6 |
| PILOT-PALCOR-GNL | 5864 | 9 |
| PILOT-PALCOR-PAQ | 5865 | 6 |

La repetición posterior al despliegue confirmó nuevamente los 260 precios y la idempotencia. No se agregaron reglas nativas ni se configuró una marca a los productos automáticamente.

**Navegador:** ficha PALCOR PAQ con 6 tramos, costo 61.59 y márgenes visibles; asistente +5% con 6 líneas de vista previa, cerrado sin aplicar. Sin errores JavaScript. No se insertaron ni cobraron ventas. Las cinco pruebas F4 anteriores volvieron a pasar tras la importación; la inserción integral en ticket continúa sujeta a la caja desbloqueada, como se documentó en el trabajo F4.

## Operación

Instancia saludable tras actualizar únicamente `rdd_pricelist_wizard`. Respaldo final PostgreSQL:

`/opt/sayrax/instances/rddv20v1/backups/pre-tiers-20261130T010007Z.dump`

Log de actualización:

`/opt/sayrax/instances/rddv20v1/backups/update-tiers-20261130T010007Z.log`

Las marcas empiezan vacías; las asigna el usuario. El aumento masivo opera únicamente sobre tramos ya capturados/importados. No se migró automáticamente el resto del catálogo. Recargar POS después de modificar precios; este cambio no implementa actualización instantánea de cajas abiertas.

[Guía de uso](GUIA_TRAMOS_PRECIOS.md). Pruebas reproducibles en `rdd_pricelist_wizard/tests/README.md`. Evidencias locales en `/home/erik/OdooProyectos/Odoo20e/docs/tramos_precios_20261129/`: logs de regresión y despliegue, `product_tiers.png` y `mass_preview.png`. El clon de pruebas permanece disponible con sus 57 crons desactivados.
