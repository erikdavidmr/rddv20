# Separación y desinstalación de PUC — solo clon

## Alcance y estado

Implementación local en rddv20_repo y candidata bajo /tmp/puc-stage-a y /tmp/puc-stage-b del contenedor. Se usó exclusivamente la base rddv20v1_tiers_test. No se hizo git pull en el checkout del servidor principal, no se actualizó su base y no se reinició su servicio. El repositorio principal del servidor permanece en 0eefe1f; la copia candidata es independiente. No se hizo commit/push de esta entrega.

Respaldo previo de la base clon: /opt/sayrax/backups/rddv20v1/puc-qa-20261210T023937Z/clone.dump; catálogo verificado con pg_restore --list.

## Ciclo ejecutado

1. Núcleo original + módulo temporal: instalación exitosa. El pre_init_hook transfirió identidades XML de vista, grupo, privilegio, categoría y crons. Los valores PUC por compañía se conservaron exactamente, contrastando checksum de las columnas completas.
2. Núcleo separado actualizado: los diez campos PUC quedaron registrados exclusivamente en rdd_puc_retirement. Los valores PUC, las cotizaciones piloto y los documentos permanecieron iguales.
3. Desinstalación nativa de rdd_puc_retirement: exitosa. Estado final uninstalled; rdd_module y rdd_pricelist_wizard siguen installed. Cero campos PUC en modelos de producto, cero columnas PUC en las tablas de producto, sin tareas ni vistas que consulten puc_multicompany. La eliminación de los valores PUC en el clon es deliberada; su recuperación requeriría respaldo.
4. Se actualizó otra vez el núcleo limpio para verificar que la retirada no depende de tener el módulo temporal instalado.

## Comparaciones y pruebas

- 160 cotizaciones (cuatro pilotos, cinco tarifas, ocho cantidades) idénticas antes y después.
- 80 cálculos de F4 por cantidad y 20 presupuestos idénticos antes y después.
- Herencia de tarjeta +2% comprobada en precios unitarios, antes y después; reglas tarjeta preservadas.
- 20 tickets individuales y cinco conjuntos calculados mediante pos.order.new y _compute_prices nativos; importes e impuestos sin diferencias frente al estado anterior.
- Prueba visual en Chrome headless aislado contra servidor HTTP exclusivo del clon: entrada por autenticación normal, F4, búsqueda de los cuatro pilotos, cantidades 0.25 kg / 3 paquetes y Agregar al Ticket. Total regular efectivo 606.39; botón normal Tarjeta aplica lista 73 y total 618.53. F4 tarjeta PALCOR a 250 g: 28.26. No se procesaron pagos ni se imprimieron recibos cobrados. ui_cash.json, ui_card.json, ui_f4.json y capturas documentan el resultado.
- 30 regresiones ORM después de desinstalar: tres de costo/margen, veinte de tramos y siete de wizard; todas aprobadas. Dos comprobaciones estáticas de separación también aprobadas.
- Usuarios cajeros 12/13 conservan compañías y grupos; se conservaron 5,855 productos plantilla, 5,855 variantes, 11 pedidos POS, 34 líneas, 18 movimientos contables, 36 movimientos de inventario y cero pedidos de compra del clon.

La diferencia de un centavo entre sumar cotizaciones F4 independientes y el ticket conjunto sigue siendo el redondeo global nativo: 606.38 frente a 606.39 en efectivo y 618.52 frente a 618.53 con tarjeta. Los tickets conjuntos coinciden antes y después de la retirada.

## Configuración temporal y limpieza

La carga visual detectó una asignación previa de empleado de Islas en caja San Juan, bloqueada por la regla multicompañía de HR. Se filtraron temporalmente las listas de empleados de la caja 53 a su compañía y se desactivó su acceso por empleado para probar como administrador autenticado. No se cambiaron PIN, contraseñas ni grupos. Se restauraron íntegramente ambos ajustes al terminar. Esto no es una prueba de aceptación con cajeros mínimos ni corrige la inconsistencia previa del clon.

El único borrador de navegador de la prueba se identificó por UUID ec545e54-7633-4a63-89b2-626bd9ff0f4f y se descartó; el script solo permite eliminarlo si existe y está en draft. Los conteos finales se compararon de nuevo con la instantánea. Navegador aislado, túnel y servidor QA detenidos; credenciales temporales locales retiradas.

## Límites antes de pasar a principal

Esta prueba acredita la separación y retirada y los flujos piloto. No certifica todas las reglas antiguas del catálogo: al retirar PUC, las reglas antiguas basadas en costo pasan al costo estándar y pueden cambiar de precio. No se realizaron cobros bancarios, timbrado ni validación de impresora. Mantener el respaldo y comparar catálogo/sucursales antes de autorizar una aplicación en la base principal.

## Alcance de arranque aclarado por el usuario

Odoo 20 será un arranque limpio. Se migrarán contactos, catálogo de productos, listas con porcentajes, costos iniciales, saldos iniciales y documentos abiertos: cuentas por cobrar/facturación pendiente y cotizaciones/ventas pendientes con precio fijo. No se migrará histórico de ventas o facturación cerrada ni histórico de PUC. Odoo 18 se respaldará para consulta histórica.

Por tanto, igualar todos los precios históricos PUC no es un criterio de aceptación ni una condición para retirar PUC. El comparativo histórico queda como diagnóstico. Los criterios de arranque son: costo inicial correcto por compañía/unidad para los productos sujetos a margen; método AVCO configurado; fórmula de margen sobre venta acordada y herencia de tarjeta; preservación del precio pactado en los documentos abiertos; y saldos iniciales sin duplicidad con documentos migrados. Las diferencias previstas por abandonar PUC son aceptadas como cambio de modelo. Los costos cero del clon no demuestran que los costos iniciales del arranque futuro estén completos.

Esta aclaración no autoriza borrar datos de la base principal ni cargar saldos o documentos sin el procedimiento y archivos de migración correspondientes. No se ejecutaron esas acciones.
