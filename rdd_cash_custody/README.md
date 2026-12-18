# Control de efectivo RDD (`v20.0.1.6.0`)

Módulo para Odoo 20. Controla el efectivo desde el cierre del PDV hasta la conciliación bancaria, incluyendo el desglose de billetes y retiros, candado de autorización en pagos con tarjeta, incidencias con recepción directa de dinero o reposición bancaria, vistas móviles Kanban y reporte consolidado en Excel.

## 1. Configuración inicial

1. **Empresas y permisos** (`Ajustes → Usuarios y compañías → Usuarios`):
   - Asigna **Control de efectivo / Operación** a cajeros/encargados y al mensajero (ej. Rodrigo). Habilita las sucursales donde opera y, para reportar depósitos, la empresa fiscal propietaria del diario bancario.
   - Asigna **Tesorería** a quien autoriza diferencias de arqueo, revisa comprobantes y consulta el reporte consolidado.
   - Quien aplica y concilia abonos bancarios necesita acceso de **Contabilidad**.
2. **Caja / Punto de venta** (`Punto de venta → Configuración → Puntos de venta` → sección **Control de efectivo RDD**):
   - **Arqueo de cierre con autorización:** exige desglose de efectivo y autorización de Tesorería si hay diferencias.
   - **Cuenta de efectivo en tránsito:** cuenta de activo corriente conciliable distinta a la de caja/suspenso (ej. `RDD700 Efectivo en tránsito RDD`).
   - **Mensajero predeterminado:** se propone automáticamente al abrir la entrega de efectivo (ej. `Rodrigo Tapia Rodriguez`).
   - **Responsable de sucursal** y **Notificar incidencias a:** reciben notificación automática en el chatter al registrarse cualquier faltante o sobrante.
   ![Configuración de caja RDD](static/description/captures/config-caja-rdd.png)
3. **Candado de autorización en tarjetas** (`Punto de venta → Configuración → Métodos de pago`):
   - En cada método de pago de **Tarjeta / TPV** (crédito, débito, TPV MIFEL), activa **Exigir número de autorización**.
   - Al validar una venta en el PDV con tarjeta, Odoo solicita el folio/número de autorización del voucher antes de cerrar la venta (guardándolo en `pos.payment.transaction_id`). Si no se captura, bloquea el cobro y obliga a cambiar de forma de pago.
   ![Configuración de método de pago con autorización obligatoria](static/description/captures/config-tarjeta-auth.png)

## 2. Flujo operativo paso a paso

### Paso 1 — Cierre de caja, desglose y preparación del sobre
1. Al cerrar la sesión en el PDV, el cajero captura el conteo por denominación y por método de pago. Si hay diferencia, captura el motivo y Tesorería autoriza el cierre desde la sesión.
2. En la sesión cerrada pulsa **Entrega de efectivo**: el sobre se prellena con teórico, contado, motivo y mensajero predeterminado, y conserva la pestaña **Desglose de billetes y retiros** junto con el botón **Imprimir desglose (2 copias)** (Sucursal y Caja General).
   ![Sobre con desglose de billetes y retiros](static/description/captures/sobre-desglose.png)
3. Si la diferencia del arqueo ya fue autorizada en el cierre del PDV, **Preparar entrega** no exige doble autorización y genera automáticamente las incidencias de arqueo (efectivo y/o tarjeta/transferencia) notificando a cajero, responsable de sucursal y RH/Tesorería.

### Paso 2 — Recepción sellada y conteo del mensajero (móvil)
1. En **Control de efectivo → Sobres y entregas** (con vista **Kanban** optimizada para celular), el mensajero confirma el sello íntegro, firma y pulsa **Firmar recepción sellada**. Odoo genera la póliza automática de salida de caja a efectivo en tránsito.
2. Al contar el contenido del sobre, registra el importe verificado y pulsa **Registrar conteo**. Si cuadra exacto no exige nota ni evidencia; si hay diferencia, solicita motivo/evidencia y abre la incidencia del sobre.

### Paso 3 — Depósitos fusionados y conciliación bancaria
1. En **Control de efectivo → Depósitos**, el mensajero crea un depósito por empresa fiscal y selecciona los sobres verificados de las distintas sucursales de esa entidad. Al elegir cada sobre se muestra la sucursal y el saldo disponible, autollenando el importe y sumando el total del depósito.
2. Adjunta la foto/comprobante del banco y pulsa **Reportar depósito**.
3. Tesorería valida el comprobante y Contabilidad selecciona el abono del extracto bancario y pulsa **Aplicar y conciliar abono**.

### Paso 4 — Faltantes por aclarar: recepción directa de dinero o reposición bancaria
En **Control de efectivo → Faltantes por aclarar** (vistas **Lista**, **Kanban** y **Pivot** agrupable por Sucursal, Cajero, Origen, Estado y Mes):
- **Recepción directa de dinero (ideal para faltantes de arqueo):** tanto el mensajero asignado como Tesorería capturan **Importe recibido**, **Fecha de recepción**, **Entregado por** (ej. *Cajera Ana López (Caja 1)*), nota y comprobante opcional, y pulsan **Registrar dinero recibido**. Al cubrir el saldo pendiente, la incidencia se cierra automáticamente (`Resuelta`) dejando rastro en el chatter.
  ![Incidencia resuelta mediante recepción directa de dinero](static/description/captures/incidencia-dinero-recibido.png)
- **Reposición bancaria:** para faltantes de contenido de sobre con salida en tránsito, Tesorería/Contabilidad puede registrar abonos bancarios parciales o totales y conciliarlos contra la partida de tránsito.
- **Reporte de faltantes:** la vista de lista y tabla dinámica permite consultar y exportar todos los faltantes por cajero, sucursal y fecha de cierre.
  ![Reporte de faltantes por aclarar](static/description/captures/incidencias-reporte.png)

### Paso 5 — Reporte consolidado de efectivo (Excel)
En **Control de efectivo → Reporte consolidado**, Tesorería elige el rango de fechas de cierre (y opcionalmente empresa fiscal o sucursal), pulsa **Consultar** y puede descargar **Exportar Excel** con tres hojas: **Por sucursal y fecha**, **Totales por empresa** y **Detalle por cierre**.
