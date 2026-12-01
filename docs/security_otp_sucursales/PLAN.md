# Seguridad OTP y cajeros por sucursal

Alcance autorizado: rddv20_repo. Corregir acceso directo a códigos y auditorías, vincular solicitudes al usuario/empleado/caja/sesión/acción/ticket, limitar intentos y consumo único concurrente. Conservar el mecanismo presencial existente sin cambiar ni rotar PIN maestro. WhatsApp y ambos canales quedan fuera del pendiente.

1. Reproducir accesos indebidos en la base aislada, con transacciones revertidas.
2. Cerrar permisos y sustituir registros de aprobación arbitrarios por validación del servidor.
3. Aplicar restricciones globales de caja/sucursal a configuración, sesión, órdenes, líneas, pagos e informes; proteger ruta HTTP y carga de datos.
4. Validar ORM y HTTP con usuarios cajeros sin administración; comprobar también acceso legítimo y administradores.
5. Documentar pruebas y limitaciones. No enviar códigos a terceros durante las pruebas.

Los tickets todavía no sincronizados existen en el navegador. La protección del servidor cubre los registros recibidos; impedir manipulación de un navegador antes de enviar una venta exige otro diseño de captura y sincronización obligatoria. No se afirmará que una restricción visual lo resuelve.

## Validación del candidato

Base aislada `rddv20v1_tiers_test`, con copia de usuarios existentes: 12 (Usuario San Juan) y 13 (Usuario Islas), autenticados por HTTP con grupo POS usuario e interno, sin grupos administrador POS/sistema. Las claves de prueba se cambiaron exclusivamente en esa copia y nunca se guardan en Git.

- 37 regresiones ORM, con rollback por prueba; 11 contratos del módulo; cuatro escenarios JavaScript de reducción/borrado.
- 20 comprobaciones HTTP con ambos usuarios: caja permitida, otra sucursal, carga de sesión ajena, lectura de OTP/auditorías, configuración y cierre directo.
- Dos validaciones simultáneas del mismo código: una aprobación; la otra petición rechazada por bloqueo.
- Navegador San Juan: selección normal de su empleado (rol cajero), agregar piloto mediante F4, intentar borrar, autorización requerida, cancelar y línea conservada. Sin cambiar rol ni estado de seguridad mediante JavaScript.
- El envío de correo se sustituyó por un stub en las pruebas; se verifica generación, fallo de entrega, invalidación y el contenido de importes. No acredita entrega SMTP real ni se enviaron mensajes a terceros.

Se comprobó además un cierre autorizado completo por HTTP con Usuario Islas: sesión de prueba 32, vacía, creada exclusivamente en la copia; OTP validado y cierre nativo completado. El código de esa prueba se preparó en una fixture privada, sin envío de correo.

Evidencia sin secretos: `validation.json`, `http_cashiers.json`, `concurrency.json`, `authorized_close.json` y `cajero_12_borrado_bloqueado.png`. El acceso POS de Islas se comprobó por HTTP; su carga visual completa no se da por validada (el catálogo de la copia permaneció cargando).

## Controles aplicados

OTP y auditoría sin CRUD para cajeros. Solo métodos privados del servidor elevan permisos después de validar identidad y alcance. No se admiten auditorías fabricadas con `getting_all_data`. Códigos criptográficos de seis dígitos, máximo cinco intentos, un minuto entre solicitudes y revocación si falla el correo. Un código se vincula al solicitante, empleado, caja, sesión, acción, ticket, línea y cantidad destino o importes de cierre. Los códigos consumidos se borran del campo y no se copian a la auditoría ni se escriben en logs.

Reglas globales de acceso para caja, sesión, orden, línea, pago e informe POS: las concesiones nativas de otros grupos no amplían el alcance de un cajero. También se valida la URL POS, carga de datos, creación de sesiones y métodos nativos que usan sudo. Un cajero no puede modificar configuración, identidad/caja/sesión del ticket ni mover la sesión a una caja con menos restricciones.

El cierre y las bajas/reducciones de registros sincronizados exigen un permiso generado por validación del servidor, consumible una vez durante cinco minutos. Se comparan importes de cierre y UUID/cantidad de la línea. Las ediciones autorizadas de líneas ya guardadas se sincronizan inmediatamente. Recuperar o mover pedidos de una sesión antigua a otra requiere intervención administrativa; el cajero no puede cambiar ese ámbito por RPC.

## Configuración dirigida y conservación

`configure_cashiers.py` trabaja únicamente sobre las cuentas existentes 12/13 y sus asignaciones de caja en San Juan/Islas. Activa acceso por empleado y las deja como cajeros, conservando las cajas antes asignadas y asignando Islas Caja 1 si falta empleado. No crea ni cierra sesiones y no modifica contraseñas ni PIN. Compara huellas de precios piloto, ventas, PIN anteriores, contraseñas y grupos/compañías de Esteban y Miguel antes de confirmar.

Las otras sucursales siguen pendientes de migración/asignación de sus cajeros. La privacidad de venta acumulada/cierre ciego, ticket único, bloqueo de negativos y políticas fiscales siguen fuera de este cambio. El PIN maestro fijo y oculto y WhatsApp/ambos se excluyen de pendientes por instrucción expresa del usuario.

## Repetir pruebas

En Python del contenedor, contra la base aislada y con los módulos actualizados:

```bash
SECURITY_DB=rddv20v1_tiers_test python3 /mnt/extra-addons/rddv20/pos_restaurant_restiction_and_validation/tests/security_regression.py
```

La suite usa las cajas piloto 53/54 y requiere la sesión piloto abierta. Nunca confirmar sus transacciones ni ejecutar las pruebas HTTP mutantes sobre producción. Las credenciales de prueba se mantienen en archivos privados temporales, fuera de Git.

## Despliegue y comprobación final

Código ee1ba35 publicado en main de GitHub rddv20 y aplicado mediante git pull en la instancia rddv20v1. Módulos actualizados: restricciones 20.0.1.3.0 y rdd_module 20.0.2.1.0. Backup completo de base validado con pg_restore --list; ruta en deployment.json, permisos privados.

Usuarios 12/13 configurados en la base principal con las mismas contraseñas: San Juan cajas 53/54, Islas caja 45; sin administración POS/sistema. Verificación posterior de huellas: precios piloto, ventas, PIN preexistentes, contraseñas y derechos administrativos sin cambios. No se creó ni cerró una sesión en la base principal.

Se corrigió un incidente de permisos del checkout: archivos nuevos habían quedado privados para root y el proceso Odoo omitía los módulos. Se ajustaron solo archivos versionados a 0644 y directorios a 0755; se reinició la instancia. Comprobación final: 14 bloqueos de seguridad en transacción de solo lectura con los usuarios reales y sin sudo en el actor; hash del código cargado igual al repositorio; servicio healthy, autenticación administrativa conservada y endpoint público de aprobación arbitraria bloqueado por HTTP. Ver live_verification.json y deployment.json. La autenticación de cajeros por HTTP y el cierre completo se probaron en la copia aislada; no se restablecieron contraseñas en la base principal para iniciar sesión como ellos.
