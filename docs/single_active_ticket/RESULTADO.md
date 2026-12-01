# Un ticket activo por caja y navegador

Implementado en rddv20_repo, módulo pos_restaurant_restiction_and_validation 20.0.1.4.0.

## Configuración y uso

Punto de Venta → Configuración → Ajustes: seleccionar caja → **Tickets activos por navegador**. También aparece en la ficha de la caja. Opciones: **Un ticket activo** (predeterminado para cajas existentes y nuevas) e **Ilimitado**. Guardar y recargar todas las pestañas del POS.

Un ticket vacío, una devolución y una venta con pago parcial ocupan el cupo. Cobrar o cancelar con la autorización existente permite comenzar otra venta. F4 sigue disponible. No se modifica el cliente ni las líneas al intentar abrir otra venta. Las órdenes anteriores múltiples no se borran: pueden resolverse y bloquean nuevas altas mientras sigan pendientes.

El modo uno reserva una sola pestaña editable por origen/base/caja en el mismo perfil de navegador. Otra pestaña muestra un aviso; cerrar la primera y pulsar Reintentar recarga y recupera los datos locales. Se utiliza Web Locks antes de leer IndexedDB/inicializar el dispositivo, sin leases temporales. HTTPS y un navegador compatible son necesarios. Otros perfiles/equipos tienen contexto propio; no se impone un cupo SQL global ni se ofrece protección contra modificar JavaScript con herramientas de desarrollo.

## Validación

Base aislada rddv20v1_tiers_test. Autenticación normal con las cuentas existentes Usuario San Juan (12, empleado 53, caja 53) y Usuario Islas (13, empleado 101, caja 45), sin administración y sin cambiar roles en JavaScript. San Juan usó el piloto de gomitas; Islas usó Powerade de su catálogo, sin alterar seguimiento por lote. Se preparó un servicio QA de respaldo solo en la copia; no se cambió el catálogo de producción.

Ambos completaron: bloqueo con +, rechazo de creación directa, recuperación del mismo ticket tras recarga, segunda pestaña bloqueada, reintento tras cerrar la primera, cobro real en efectivo en la copia y nuevo ticket permitido, cambio de política denegado al cajero y varios tickets permitidos en Ilimitado. Sin errores de página. Ver cashiers.json y capturas de ambos modos y de las segundas pestañas.

Pruebas adicionales: 11 escenarios Node de tickets (incluidos pagos parciales, pagados/cancelados, otras cajas, drafts de otro dispositivo, devolución sin mezcla y conservación de tickets previos), cuatro escenarios de autorización de cantidades, 12 contratos Odoo y las 37 regresiones de seguridad OTP previas, todos aprobados. Las pruebas inicialmente fallaron antes de implementar el campo y la guardia. Web Locks real en Chrome: cuatro comprobaciones de exclusión, recarga al reintentar, conservación de datos locales y recuperación tras recargar; ver locks.json.

La revisión de código detectó y se corrigió la adquisición tardía del lock. La segunda revisión no identificó nuevos problemas importantes. Los cobros son de prueba en la copia; no se timbraron facturas ni se enviaron notificaciones a terceros.

## Despliegue y comprobación final

Commit ed43e65 publicado en main de GitHub rddv20 y aplicado con git pull. Se actualizó el módulo a 20.0.1.4.0 con respaldo completo validado por pg_restore --list. Se usó umask 022 para el checkout; los respaldos permanecen privados. El servicio está healthy.

Las 32 cajas activas quedaron en one por inicialización del nuevo campo, y pueden cambiarse individualmente a unlimited desde ajustes o ficha de la caja. Los usuarios reales 12/13 conservan permisos de cajero y sus cajas (53/54 y 45); una transacción de solo lectura confirmó que no pueden cambiar la política. Se cotejaron hashes de Python y JavaScript cargados contra el repositorio y se verificó por HTTP el bootstrap one y los nuevos módulos en el bundle servido. Ver live.json, live_http.json y deployment.json.

Se conservaron precios piloto, ventas, PIN, contraseñas y derechos administrativos según las huellas del respaldo. No se crearon ventas ni se abrieron/cerraron sesiones en producción para probar el límite. Los cobros, cambios de modo y autenticaciones de cajeros se ejecutaron en la copia aislada; no se cambiaron sus contraseñas reales para iniciar sesión en producción. Recargar las pestañas del POS que ya estaban abiertas para aplicar la nueva versión.
