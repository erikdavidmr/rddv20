# Enlace Factura-Venta y Corte de Ventas / CxC RDD

Módulo para Odoo 20 que permite:

1. **Vincular facturas creadas manualmente en Contabilidad** (`account.move`) con una o más **Órdenes de Venta** (`sale.order`), incluso cuando la factura no se generó desde el botón *Crear factura* del pedido.
2. **Candado por diario de ventas** (`rdd_require_sale_order` en `account.journal`): bloquea publicar facturas de cliente en diarios configurados (por ejemplo, el diario de Ventas) si no tienen una orden de venta relacionada.
3. **Tablero de Corte de Ventas y CxC** (en **Ventas → Reportes → Corte de Ventas y CxC**): muestra por pedido confirmado el total facturado, cobrado en efectivo, cobrado en banco/transferencia, total cobrado, saldo pendiente (CxC), porcentaje cobrado, fechas de pago y pagos del cliente pendientes por aplicar.
