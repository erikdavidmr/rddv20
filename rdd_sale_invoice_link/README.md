# Enlace Factura-Venta y Corte de Ventas / CxC RDD (`v20.0.1.0.0`)

Módulo para Odoo 20 que conecta las facturas creadas manualmente en Contabilidad con sus órdenes de venta (`sale.order`), aplica un candado configurable por diario de ventas y ofrece a Caja General / Tesorería el tablero **Corte de Ventas y CxC** sin depender de hojas de Excel externas.

## 1. Configuración inicial

1. **Crear/configurar el diario de Ventas dedicado (`VW`)** (`Contabilidad → Configuración → Diarios`):
   - Crea un diario tipo **Ventas** por cada empresa fiscal (ej. `Ventas Mayoreo / Pedidos`, código **`VW`**) utilizando la misma cuenta de ingresos que el diario `Sales (INV)`.
   - Activa la casilla **Exigir orden de venta en facturas** (`rdd_require_sale_order`).
   - *Recomendación contable:* activa este candado únicamente en `VW` y **no** en `Sales (INV)` ni en `POSS`, para no bloquear facturas globales de PDV o facturas directas de contabilidad.
   ![Configuración del diario VW con candado de orden de venta](static/description/captures/diario-vw-candado.png)
2. **Permisos para Caja General (Rodrigo):**
   - En `Ajustes → Usuarios`, asigna al usuario acceso a las compañías/sucursales, **Ventas: Todos los documentos** y **Contabilidad: Solo lectura** para que pueda consultar el tablero y abrir las facturas relacionadas sin modificar pólizas.

## 2. Uso paso a paso (con ejemplo de prueba)

### Paso 1 — Vincular una factura manual en Contabilidad a su Orden de Venta
1. Cuando Ventas o Contabilidad crea una factura de cliente directamente en el diario **`VW`** (por ejemplo `VW/2026/00001` por `$10,000.00` a *Distribuidora Dulces del Centro (Demo)*), selecciona el pedido en el campo **Órdenes de venta relacionadas** (`S00005`).
2. Si se intenta publicar la factura sin seleccionar una orden de venta, Odoo bloquea la publicación con un aviso claro.
   ![Factura manual en diario VW vinculada a orden de venta](static/description/captures/factura-manual-enlace.png)

### Paso 2 — Seguimiento de cobros y CxC dentro del pedido (`sale.order`)
Al abrir el pedido **`S00005`**:
- Aparece el botón inteligente **Facturas RDD** con todas las facturas vinculadas (nativas y manuales).
- La pestaña **Cobro y CxC** muestra en tiempo real el resumen:
  - Total facturado: `$10,000.00`
  - Cobrado efectivo: `$2,000.00`
  - Cobrado banco / transf.: `$3,000.00`
  - Total cobrado: `$5,000.00` (**50%**)
  - Saldo por cobrar (CxC): `$5,000.00` (`Pago parcial`)
  - Fechas de pago y **Pagos del cliente por aplicar** (anticipos/pagos sin conciliar del cliente).
  ![Pestaña Cobro y CxC en la orden de venta S00005](static/description/captures/pedido-cobro-cxc.png)

### Paso 3 — Tablero *Corte de Ventas y CxC* para Caja General
En **Ventas → Reportes → Corte de Ventas y CxC** (vistas **Lista**, **Kanban móvil** y **Pivot**):
- Filtra automáticamente por **Pedidos confirmados** y ofrece filtros rápidos: *Con saldo CxC*, *Sin factura*, *Pago parcial* y *Pagados*.
- Muestra totales al pie de la tabla (en el ejemplo: `$17,150.00` en ventas, `$16,900.00` facturado, `$2,000.00` efectivo, `$9,000.00` banco, `$11,000.00` cobrado y `$5,900.00` pendiente en CxC).
  ![Tablero Corte de Ventas y CxC con pedidos pagados, parciales, por cobrar y sin factura](static/description/captures/tablero-corte-ventas-cxc.png)
