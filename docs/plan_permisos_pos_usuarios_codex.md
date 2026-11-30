# 📋 PLAN DE TRABAJO TÉCNICO PARA CODEX
## Configuración de Usuarios por Sucursal, Permisos Restringidos POS y Notificaciones de Autorización (Odoo 20)

**Fecha:** 29 de noviembre de 2026  
**Autor:** Antigravity (Google DeepMind)  
**Ejecutor:** Codex  
**Instancia Destino:** Odoo 20 Enterprise (`rddv20v1-odoo`, DB: `rddv20v1_20`, Servidor: `74.208.141.204`)  
**Módulos Clave:** `pos_restaurant_restiction_and_validation`, `rdd_module`, `point_of_sale`, `hr`  

---

## 🎯 1. OBJETIVO DEL PLAN

Configurar el esquema integral de usuarios y permisos en Odoo 20 para que el cliente realice sus pruebas en todas las sucursales:
1. **Un Usuario Cajero "Mortal" por Sucursal:**
   - Creado a partir del catálogo histórico de Odoo 18.
   - Con acceso estricto **ÚNICAMENTE a su subcompañía / sucursal** (`company_ids = [sucursal_id]`). No debe ver ni operar otras sucursales.
   - Con su empleado relacionado (`hr.employee`) en dicha sucursal.
   - Con permisos de usuario estándar de Punto de Venta (`point_of_sale.group_pos_user`), sin privilegios de administrador.
   - Asignado a `cashier_employee_ids` en las cajas de su sucursal, y con el grupo `rdd_module.rdd_point_of_sale_group` activo para que el record rule filtre solo sus cajas.
2. **Administradores Globales (Esteban y Miguel):**
   - **Esteban** (`esteban@rdd.com`, ID 5) y **Miguel** (`miguel@rdd.com`, ID 6) deben tener acceso a **TODAS las compañías** (`company_ids = 1..11`).
   - Con permisos de Administrador de POS (`point_of_sale.group_pos_manager`) y Administrador de Ajustes (`base.group_erp_manager`).
   - Asignados como Gerentes en `manager_employee_ids` en todas las cajas de todas las sucursales.
3. **Activación de Candados y Notificaciones de Borrado en Cajas:**
   - Activar en `pos.config` las restricciones de borrado de líneas, cancelación de tickets y cierre de sesión.
   - Configurar `otp_delivery_method = 'email'` y `manager_approval_email = 'esteban@rdd.com, miguel@rdd.com'`.
   - Probar y validar que al intentar borrar una línea con un usuario mortal se detone la solicitud de OTP y se genere el registro en `pos.approval.otp` y el correo en cola (`mail.mail`).

---

## 🏢 2. MAPA DE SUCURSALES, COMPAÑÍAS Y CAJAS EN ODOO 20

| # | Sucursal / Entidad | ID Co. | Cajas Activas en POS (IDs) | Login O18 de Referencia |
|---|---|---:|---|---|
| 1 | **Sucursal San Juan** | 6 | `PDV SanJuan Caja 1` (53), `PDV SanJuan Caja 3*` (54) | `pdv.sanjuan@elreydeldulce.com` |
| 2 | **Sucursal Islas** | 5 | `PDV Islas Caja 1` (45), `Caja 2` (46), `Caja 3` (47), `Caja 4*` (48), `Caja 5 Mayoreo` (49), `Caja 6* Mayoreo` (50), `Almacén Islas Caja 1` (52) | `pdv.islas@elreydeldulce.com` |
| 3 | **Sucursal Pie de la Cuesta** | 7 | `PDV Pie Cuesta Caja 1` (55), `PDV Pie Cuesta Caja 2` (56) | `pdv.piedelacuesta@elreydeldulce.com` |
| 4 | **Sucursal Satélite** | 8 | `PDV Satélite Caja 1` (57), `PDV Satélite Caja 2` (58) | `pdv.satelite1@elreydeldulce.com` |
| 5 | **Sucursal Parque** | 9 | `PDV Parque Caja 1` (59), `PDV Parque Caja 2` (60) | `pdv.pparque@elreydeldulce.com` |
| 6 | **Sucursal Amsterdam** | 10 | `PDV Amsterdam Caja 1` (61), `PDV Amsterdam Caja 2` (62) | `pdv.amsterdam@elreydeldulce.com` |
| 7 | **Sucursal Américas** | 11 | `PDV Américas Caja 1` (63) | `pdv.americas@elreydeldulce.com` |
| 8 | **Escobedo / ITZANDY** | 2 | `PDV Escobedo caja 1` (26), `caja 2` (27), `caja 3` (28), `caja 4` (29), `caja 5*` (35), `caja 6*` (36), `Alm. Escobedo` (34), `Terminal` (32), `Vista real` (33), `VGuerrero` (38) | `pdv.escobedo@elreydeldulce.com` |
| 9 | **Juriquilla / ROJANO** | 4 | `PDV Juriquilla caja 1` (37) | `pdvjuriquilla19@elreydeldulce.com` |
| 10 | **Fabrica Botanas / BARCENAS** | 3 | `Fabrica Botanas caja 1` (30), `caja 2` (31), `C3` (39) | `pdv.botanas@elreydeldulce.com` |

---

## 🛠️ 3. FASES DE EJECUCIÓN DETALLADAS PARA CODEX

### FASE 1: Alta / Estandarización de Usuarios y Empleados por Sucursal
Crear o ajustar en `rddv20v1_20` mediante script Python con ORM:

1. **Para cada sucursal (Compañías 2, 3, 4, 5, 6, 7, 8, 9, 10, 11):**
   - **Usuario (`res.users`):**
     - `name`: Nombre descriptivo (ej. `Cajero San Juan`, `Cajero Islas`, etc.).
     - `login`: Mantener el login de O18 (ej. `pdv.sanjuan@elreydeldulce.com`) para que sea familiar para el cliente.
     - `password`: Asignar contraseña estándar temporal (ej. `Pruebas2026*`).
     - `company_id`: ID de la sucursal asignada.
     - `company_ids`: `[(6, 0, [sucursal_id])]` (**REGLA ESTRICTA**: no incluir matriz ni otras sucursales).
     - `group_ids`:
       - `base.group_user` (Usuario interno).
       - `point_of_sale.group_pos_user` (Usuario normal / mortal del POS).
       - `rdd_module.rdd_point_of_sale_group` (Filtro de visibilidad de POS).
       - **EXCLUIR**: `point_of_sale.group_pos_manager`, `base.group_erp_manager`, `base.group_system`.
   - **Empleado Vinculado (`hr.employee`):**
     - `name`: `Cajero [Nombre Sucursal]`.
     - `company_id`: ID de la sucursal.
     - `user_id`: Vinculado al `res.users` creado.
     - `pin`: PIN numérico de 4 dígitos para cambio rápido de cajero en POS (ej. `1234`).

---

### FASE 2: Configuración de Administradores Globales (Esteban y Miguel)
Asegurar que los administradores tengan el alcance multi-compañía total:

1. **Usuarios:**
   - **Esteban** (ID 5, `esteban@rdd.com`) y **Miguel** (ID 6, `miguel@rdd.com`):
     - `company_ids`: `[(6, 0, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11])]`.
     - `group_ids`: Agregar `point_of_sale.group_pos_manager` y `base.group_erp_manager`.
2. **Empleados Gerente:**
   - Verificar o crear un `hr.employee` para Esteban y Miguel (o asegurar que el empleado Administrator exista en cada sucursal).
   - Asignar PIN gerencial (ej. `2026` o el PIN de gerencia acordado).

---

### FASE 3: Asignación a Puntos de Venta (`pos.config`) y Activación de Candados
Para cada `pos.config` activo de cada sucursal:

1. **Cajeros Autorizados (`cashier_employee_ids`):**
   - Asignar el empleado mortal de esa sucursal a `cashier_employee_ids`.
   - **Asegurar que el usuario mortal NO esté en `manager_employee_ids`**.
2. **Gerentes Autorizados (`manager_employee_ids`):**
   - Asignar el empleado de Esteban, Miguel y/o Administrator a `manager_employee_ids`.
3. **Activación de Candados en `pos_restaurant_restiction_and_validation`:**
   - `enable_pos_restaurant_restiction = True`
   - `enable_restriction_on_orderline_delete = True`
   - `enable_restriction_on_order_delete = True`
   - `enable_restriction_on_session_close = True`
   - `otp_delivery_method = 'email'` (o `'both'`)
   - `manager_approval_email = 'esteban@rdd.com, miguel@rdd.com'`
   - `otp_mail_template_id = 46` (*POS: Código Temporal de Autorización (OTP)*)
   - `otp_validity_minutes = 10`

---

### FASE 4: Validación Automatizada del Flujo de Borrado y Notificación
Desarrollar y ejecutar un script de prueba ORM en Odoo 20:

1. **Simulación de Solicitud de Borrado:**
   - Invocar el método `pos.approval.otp.action_request_otp({ ... })`:
     - `config_id`: 53 (`PDV SanJuan Caja 1`).
     - `session_id`: Sesión activa de prueba.
     - `cashier_id`: Empleado mortal de San Juan.
     - `action_type`: `'orderline_deleted'`.
     - `details`: `'Intento de borrado de 1 pza PILOT-PALCOR-PAQ'`.
     - `order_number`: `'Test-001'`.
   - Verificar que el método retorne `{'success': True}`.
2. **Validación de Código OTP y Correo en Cola:**
   - Verificar que se creó un registro en `pos.approval.otp` con `code` de 6 dígitos numéricos.
   - Verificar que se generó un registro en `mail.mail` dirigido a `esteban@rdd.com, miguel@rdd.com` con el asunto y el código OTP en el cuerpo.
   - Simular la validación del código con `pos.approval.otp.action_validate_otp(otp_code, ...)` confirmando que se marque como `is_used = True`.
3. **Validación de Filtro Multi-Compañía:**
   - Conectarse con el usuario de San Juan (`pdv.sanjuan@elreydeldulce.com`) y ejecutar `env['pos.config'].search([])`:
     - Debe ver únicamente las cajas 53 y 54 de San Juan.
     - No debe ver cajas de Islas, Satélite, ni Escobedo.

---

### FASE 5: Entrega del Reporte y Credenciales
Al finalizar la ejecución, Codex debe generar un documento resumen:
- Tabla completa de usuarios creados/actualizados.
- Sucursal asignada y compañía ID.
- Login y contraseña temporal para el cliente.
- Empleado vinculado y PIN de cajero.
- Cajas autorizadas en cada sucursal.
- Confirmación de la prueba de notificación OTP de borrado de líneas.

---

## 🔒 4. RECORDATORIOS OPERATIVOS PARA CODEX
- Ejecutar los scripts mediante `docker exec rddv20v1-odoo python3 /tmp/...`.
- Si se requiere actualizar el módulo `pos_restaurant_restiction_and_validation`, usar siempre `--http-port 8099` para evitar colisión de puerto con el proceso en producción.
- No dejar sesiones abiertas corruptas en las cajas tras las pruebas.
