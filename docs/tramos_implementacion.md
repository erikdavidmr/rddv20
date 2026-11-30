# Ejecución del plan de tramos de precios

Se ejecutan las cinco fases de docs/plan_tramos_precios_codex.md en una rama aislada y un clon de la base antes del despliegue.

Ajustes al diseño para Odoo20 y datos existentes:
- Restricción única mediante models.Constraint; márgenes y costo no almacenados, calculados en compañía explícita del tramo. El costo es standard_price; no se consulta PUC.
- Cada regla sincronizada queda vinculada al tramo propietario. Cambiar/eliminar un tramo solo mueve/elimina esa regla; nunca se limpian reglas ajenas por comparación general de cantidades. Importar reglas permanentes existentes conserva IDs y precios y rechaza duplicados ambiguos.
- Sincronización desde CRUD del tramo (también importaciones/API), con soporte de One2many al guardar producto. Idempotente y sin recursión. Las listas de tarjeta se excluyen y conservan herencia.
- Regular se identifica mediante campo explícito en producto, predeterminado a la lista Regular San Juan por nombre. list_price solo se actualiza desde su umbral1.
- No existe marca en el catálogo actual: se agrega catálogo sencillo rdd.product.brand y campo opcional en producto para habilitar filtro por marca sin dependencias externas.
- Mantenimiento masivo por selección, categoría o marca, compañía y listas; vista previa con precios anteriores/nuevos y detección de cambios concurrentes antes de aplicar. No se ejecuta ningún aumento real sin selección del usuario.
- Pruebas con rollback: cuatro escalones1/5/10/20, tarjeta+2%, CRUD, eliminación del último tramo, preservación de reglas ajenas, importación idempotente, costos por compañía, duplicados, permisos, vista previa, redondeo y conflictos.
- Despliegue con respaldo y actualización offline de un solo módulo; importación inicial limitada a los cuatro nuevos pilotos, sin cambiar sus precios. Se comprueba F4 después.
