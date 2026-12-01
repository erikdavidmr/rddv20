# Single Active Ticket Implementation Plan

**Goal:** Configurar uno/ilimitado por caja y evitar tickets simultáneos en todas las pestañas del mismo navegador.

**Architecture:** Configuración Odoo en el módulo de restricciones existente, guardia central de creación y manejo de navegación, Web Lock por base/caja adquirido antes de inicializar datos. Sin límite SQL global ni eliminación automática de tickets.

**Tech Stack:** Odoo 20 Python/XML, módulos JS y patch nativo, Web Locks, Node y Playwright.

- [x] Añadir `tests/single_ticket_regression.cjs`: cargar guardia real y probar duplicados, ilimitado, pago/cancelación, otras cajas, devolución sin mezcla y datos intactos. Ejecutar y observar fallo antes de implementar.
- [x] Ampliar `tests/test_manager_approval_contract.py`: campo, valores/default, carga POS, settings y vistas; confirmar fallo en la copia aislada antes de cambiar Python/XML.
- [x] Modificar `models/model.py`, `views/pos_config_view.xml` y manifest: `active_ticket_policy` por defecto one y related editable solo mediante permisos de configuración existentes; seleccionar one/unlimited en ficha y ajustes. Subir versión a 20.0.1.4.0.
- [x] Crear `static/src/app/single_active_ticket.js`: buscar borradores por caja, bloquear creación directa con error de negocio manejado, controlar botones/navegación sin sobrescribir el pedido actual. Adquirir lock de pestaña antes de `processServerData`; conservar todas las autorizaciones del módulo.
- [x] Crear `static/src/app/single_ticket_tab_lock.js`: adquirir Web Lock exclusivo; aviso de otra pestaña con reintento; liberar en pagehide, recargar bfcache, denegar si falta la API. Probar dos peticiones concurrentes de lock.
- [x] Actualizar guía existente con opciones, ejemplo de uso y alcance por navegador/perfil/origen; mantener máximo de cinco capturas de la guía. Registrar matriz y evidencia en docs/single_active_ticket.
- [x] Subir candidato a /tmp del contenedor y actualizar exclusivamente la base aislada. Ejecutar contratos, las 37 regresiones OTP existentes y Node. Validar en navegador con usuarios 12/13: «+», Órdenes, recarga, segunda pestaña, ilimitado y progreso tras terminar/cancelar. No manipular sus roles en JS.
- [ ] Revisar el diff y resolver hallazgos. Respaldar base/configuración, commit/push y desplegar con git pull; usar umask 022 para archivos versionados y 077 solo para respaldos. Validar hash del código cargado, salud y configuración, sin cambiar precios, ventas, PIN, contraseñas ni administradores.
