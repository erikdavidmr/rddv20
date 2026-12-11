# Control de efectivo RDD

Módulo para Odoo 20. Desde una sesión cerrada del PDV, **Entrega de efectivo** abre el expediente del sobre. En el menú **Control de efectivo** están los sobres, depósitos y faltantes por aclarar.

## Configuración y recorrido

1. Asigna **Control de efectivo / Operación** a quienes preparan sobres o reciben y depositan. Habilita las sucursales correspondientes y, para el depósito, la empresa propietaria del diario bancario. Asigna **Tesorería** a quien autoriza diferencias y revisa comprobantes. La confirmación bancaria exige además acceso completo de Contabilidad.
2. En la ficha de la caja, configura **Cuenta de efectivo en tránsito** con una cuenta de activo corriente conciliable y un diario de efectivo exclusivo de la sucursal, en moneda de la empresa. Desde el cierre guarda el contado, teórico, fondo, sello y mensajero. El contado se propone desde el saldo de cierre de la sesión. En esta versión el teórico se captura a partir del arqueo. Una diferencia requiere acta, motivo y autorización de Tesorería.
3. El mensajero asignado confirma que recibió el sobre íntegro y firma en el campo de firma. En el conteo posterior registra el efectivo verificado y adjunta su evidencia. La firma publica un cargo a efectivo en tránsito y un abono a caja por el declarado del sobre. La entrega queda ligada a la póliza y el arqueo conserva su saldo original. El arqueo y el conteo generan incidencias independientes cuando hay diferencia.
4. En un depósito reparte el efectivo entre sobres verificados de la misma empresa fiscal y adjunta el comprobante. Es posible utilizar una parte del importe disponible de un sobre. La bandeja muestra el saldo restante.
5. Tesorería valida el comprobante. Contabilidad selecciona un abono real publicado del mismo diario e importe y pulsa **Aplicar y conciliar abono**. Odoo aplica a ese movimiento bancario el importe de cada sobre y concilia contra las partidas de tránsito generadas al firmar. Inclusive con varios sobres, cada aplicación conserva su importe exacto. La retirada de la conciliación desactiva la confirmación. Las incidencias siguen su propio proceso de revisión y resolución con evidencia.

## Límites de esta entrega

La apertura del siguiente turno espera la confirmación de una entrega preparada cuando la caja tiene cuenta de tránsito. Si el saldo actual del diario difiere del arqueo, Tesorería debe aclarar los movimientos antes de confirmar. La entrega usa el importe declarado porque el sobre se recibe sellado. La diferencia posterior conserva su propia incidencia.

La automatización utiliza la transacción del extracto, registrada o importada en Odoo. La contrapartida en suspenso se sustituye con un abono a tránsito por cada sobre aplicado en esa misma póliza bancaria. Si el importe del extracto difiere, Tesorería aclara la diferencia antes de aplicar el abono. Se admite un abono en moneda local por expediente. Los depósitos históricos conservan su vínculo con la partida conciliada de origen.

## Reposición parcial de un faltante de sobre

Abre el caso en **Faltantes por aclarar**, inicia la revisión y pulsa **Registrar reposición bancaria** con permisos de Tesorería y Contabilidad. Selecciona un abono publicado de la misma entidad por el importe de la reposición y adjunta el comprobante. Cada reposición reserva su importe dentro del faltante y conserva su abono y póliza.

Al pulsar **Aplicar y conciliar reposición**, Odoo toma la póliza del abono bancario, abona la cuenta de efectivo en tránsito y concilia ese importe con la salida original del sobre. El importe por aclarar disminuye solo al conciliar. La incidencia se resuelve al conciliar la diferencia íntegra y vuelve a quedar pendiente si se deshace alguna conciliación. El faltante de arqueo conserva su expediente independiente.

La modalidad implementada es una reposición abonada en banco por un faltante de contenido del sobre con salida contabilizada. La bandeja conserva la resolución manual con evidencia y póliza existente para las demás aclaraciones. Las incidencias bancarias, la captura automática del arqueo previo al ajuste y la validación visual móvil quedan para las entregas siguientes.

La prueba de integración está etiquetada `rdd_cash_custody` y usa el clon RDD con San Juan e Islas. Los usuarios, sobres, depósitos y asientos de prueba se crean en la transacción de pruebas y se revierten al terminar.

## Reporte consolidado de efectivo

En **Control de efectivo → Reporte consolidado**, Tesorería elige un rango de fechas de cierre y, si lo necesita, una empresa fiscal o una sucursal. **Consultar** muestra una fila por sucursal, fecha y moneda y un total del periodo por empresa y moneda. El botón **Ver cierres** abre el detalle de las sesiones de esa fila. Desde el detalle puedes abrir el cierre original o el sobre con los permisos correspondientes.

El rango se interpreta en la zona horaria del usuario. Los saldos son los vigentes al consultar y los depósitos se asignan al cierre de origen aunque el abono sea posterior. En el detalle se conservan la fecha y la referencia de cada depósito o reposición conciliada. Los cierres sin sobre forman parte del reporte. La columna **Sin conteo registrado** identifica los cierres cuyo conteo no está disponible para sumar en la moneda de la fila.

**Exportar Excel** descarga los mismos resultados de la consulta en tres hojas. **Por sucursal y fecha**, **Totales por empresa** y **Detalle por cierre**. Para reflejar un movimiento posterior, pulsa **Consultar** antes de exportar de nuevo.
