# MEMORIA TÉCNICA Y GUÍA DE CONTINUIDAD (HANDOVER PARA CODEX)
## Consolidación de Listas de Precios, Módulos POS y Calibración Piloto (Odoo 18 → Odoo 20)

**Fecha de actualización:** 29 de noviembre de 2026  
**Autor del handover:** Antigravity (Google DeepMind)  
**Destinatario:** Codex / Agente de continuidad  
**Ubicación de trabajo local:** `/home/erik/OdooProyectos/Odoo20e`

### Corrección de redondeo F4 y lote +5% validados

Desplegado `pos_price_checker_calculator` 20.0.1.1.1, código `7fa589f`: cotizaciones, presupuesto y pesos rápidos usan el pipeline contable nativo del POS. El caso PALCOR 250 g a $107.75/kg ahora da $29.10 en F4 y ticket. Siete grupos ORM y once pruebas de interfaz aprobados. Lote +5% aplicado y revisado únicamente en los cuatro pilotos/30 tramos; 20/20 tickets de una línea coincidieron en las cinco tarifas. Presupuesto real: $29.09 → 187 g/$29.01; $29.10 → 250 g/$29.10. Precios completos restaurados; 260 comparaciones, 20 consultas posteriores y cero órdenes de prueba. [Resultado y alcance](docs/VALIDACION_REDONDEO_F4_POS.md). Los informes previos con tres diferencias quedan superados por esta comprobación.


### Actualización: matriz de tramos y mantenimiento masivo

Las cinco fases del plan quedaron implementadas y desplegadas en `rdd_pricelist_wizard` 20.0.1.2.0, código `ceffd8b`, publicado en main. La ficha muestra tramos con costos estándar por compañía; CRUD sincroniza solo sus reglas vinculadas. Incluye importación, marca opcional y aumentos por lote con vista previa. Se importaron los 30 tramos de GOMLN/PALCOR conservando reglas, costos y precios; 260 comparaciones sin diferencias, 20 pruebas ORM aprobadas y vista previa verificada en navegador sin aplicar aumentos reales. [Resultado y límites](docs/VALIDACION_TRAMOS_PRECIOS.md).

---

## 🎯 1. OBJETIVO DEL PROYECTO Y TAREA INMEDIATA PARA CODEX

### Contexto General:
La empresa **RDD (El Rey del Dulce)** está migrando de **Odoo 18 Enterprise** a **Odoo 20 Enterprise**. En Odoo 18 se utilizaba un módulo propietario llamado PUC (*Precio Único de Costo*) que distorsionaba los costos y las listas de precios en las cajas registradoras. La decisión de negocio es:
1. **Retirar PUC por completo** y trabajar con el **costeo estándar de Odoo (Costo Promedio / AVCO)** (`standard_price`).
2. **Consolidar y depurar las listas de precios en Punto de Venta:** En Odoo 18, una sola caja cargaba más de 23,900 reglas, saturando la memoria del navegador. En Odoo 20 se optimizó para manejar un esquema limpio de **5 niveles de listas de precios**.
3. **Mantener compatibilidad con la venta a granel y presentaciones empaquetadas** sin que los cajeros requieran autorizaciones constantes de gerencia por consultar precios o ajustar cantidades.

### 📋 Misión Específica que debe ejecutar Codex:
El usuario ha detectado que en el catálogo de Odoo 18 existen dos tipos de productos con reglas escalonadas complejas que necesitan ser probados en Odoo 20:
1. **Producto con múltiples escalones de GRANEL fraccional continuo:**  
   Productos que en Odoo 18 tienen varios precios por peso (ej. de 1g a 100g, de 100g a 200g, de 200g a 500g, de 500g a 1kg, etc. con `min_quantity` como 0.01, 0.10, 0.20, 0.50, 1.0).
2. **Producto con múltiples escalones de PIEZAS por volumen:**  
   Productos que tienen precios diferenciados por cantidad de paquetes/piezas (ej. de 1 a 5 piezas, de 5 a 10 piezas, de 10 a 20 piezas, etc. con `min_quantity` escalonados como 1, 5, 10, 20...).
3. **Acciones a realizar por Codex:**
   - Conectarse a Odoo 18 y encontrar estos dos productos representativos.
   - Analizar qué precios y márgenes manejan en sus listas de precios de Odoo 18 (`L3`, `L3 MAYOREO`, etc.).
   - Replicarlos / crearlos en **Odoo 20** como productos piloto (siguiendo la nomenclatura `PILOT-...`), separando si aplica la presentación empaque vs presentación a granel para que funcionen con la calculadora F4.
   - Configurar sus reglas en las **5 listas de precios de San Juan** (`PILOTO - REGULAR SAN JUAN`, `PILOTO - REGULAR SAN JUAN 2.0`, `PILOTO - MAYOREO SAN JUAN`, `PILOTO - MAYOREO SAN JUAN 2.0`, `PILOTO - L1 PDVS SAN JUAN`).
   - Ejecutar el script de verificación para validar que los precios cambien correctamente entre Regular, Mayoreo, Tarjeta (+2%) y L1 PDVS.

---

## 🔑 2. ACCESOS, CONECTIVIDAD Y RUTAS DE SERVIDORES

> ⚠️ **REGLA DE SEGURIDAD ESTRICTA:** No imprimas contraseñas, tokens ni credenciales en logs, salidas de terminal ni prompts. Lee las credenciales localmente desde los archivos designados.

### A. Odoo 18 (Instancia Fuente - Modo Solo Lectura)
- **Propósito:** Oráculo de consulta de catálogo, costos O18 y reglas de precios históricas.
- **Archivo de credenciales:** `/home/erik/OdooProyectos/Odoo20e/accesos_instancia_base1`
  - Contiene: URL (host `rddv18-041126-sayrax-agente-41256517.dev.odoo.com`), usuario y contraseña.
  - Base de datos: `rddv18-041126-sayrax-agente-41256517`
- **Método de Conexión (Python XML-RPC):**
```python
import xmlrpc.client

lines = {}
with open('/home/erik/OdooProyectos/Odoo20e/accesos_instancia_base1', 'r') as f:
    for line in f:
        line = line.strip()
        if 'https://' in line:
            lines['url'] = line
        elif line.startswith('user:'):
            lines['user'] = line.split('user:')[1].strip()
        elif line.startswith('Password:'):
            lines['password'] = line.split('Password:')[1].strip()

url = lines['url'] if lines['url'].startswith('http') else 'https://' + lines['url']
user = lines['user']
password = lines['password']
db = url.replace('https://', '').replace('http://', '').strip('/').split('.')[0]

common = xmlrpc.client.ServerProxy(f'{url}/xmlrpc/2/common')
uid = common.authenticate(db, user, password, {})
models = xmlrpc.client.ServerProxy(f'{url}/xmlrpc/2/object')
# Listo para consultar: models.execute_kw(db, uid, password, 'modelo', 'search_read', [dominio], {'fields': [...]})
```

### B. Odoo 20 (Instancia de Pruebas y Despliegue)
- **URL Web:** `https://rddv20v1.sayrax.com/odoo`
- **Archivo de credenciales:** `/home/erik/OdooProyectos/Odoo20e/accesos_rddv20v1`
- **Host Remoto (Docker):** `74.208.141.204` (Conexión SSH: `ssh -o BatchMode=yes root@74.208.141.204`)
- **Contenedor Odoo 20:** `rddv20v1-odoo`
- **Contenedor PostgreSQL:** `rddv20v1-postgres`
- **Base de Datos Odoo 20:** `rddv20v1_20`
- **Ruta de repositorios en el servidor:** `/opt/sayrax/instances/rddv20v1/repos/rddv20`
- **Ruta del repositorio Git local:** `/home/erik/OdooProyectos/Odoo20e/rddv20_repo`
  - Remoto GitHub: `https://github.com/erikdavidmr/rddv20.git` (Rama: `main`)
- **Entorno Python local (con dependencias como openpyxl):** `/home/erik/OdooProyectos/Odoo20e/.venv/bin/python`
- **Guía de Operaciones del Servidor:** `/home/erik/OdooProyectos/Odoo19C/docs/operations/ACCESO_Y_DESPLIEGUE_RDDV20.md`

### C. Cómo ejecutar comandos Python dentro de Odoo 20:
Para ejecutar operaciones directas con el ORM de Odoo 20 sin lidiar con problemas de escape en bash/SSH:
1. Crea tu script Python localmente (ej: `/tmp/script.py`).
2. Cópialo al servidor y al contenedor:
   ```bash
   scp -o BatchMode=yes /tmp/script.py root@74.208.141.204:/tmp/script.py
   ssh root@74.208.141.204 "docker cp /tmp/script.py rddv20v1-odoo:/tmp/script.py && docker exec rddv20v1-odoo python3 /tmp/script.py"
   ```
3. Estructura básica de un script para Odoo 20:
   ```python
   import odoo
   from odoo.modules.registry import Registry
   from odoo import api, SUPERUSER_ID

   odoo.tools.config.parse_config(['-c', '/etc/odoo/odoo.conf'])
   registry = Registry('rddv20v1_20')
   with registry.cursor() as cr:
       env = api.Environment(cr, SUPERUSER_ID, {})
       # Tu código con el ORM aquí
       cr.commit()
   ```

---

## 🏛️ 3. LO QUE YA SE HA HECHO (HISTORIAL Y ARQUITECTURA)

### 1. Migración de los 8 Módulos Base a Odoo 20
Se adaptaron de Python 3.10 / Odoo 18 a Python 3.12 / Odoo 20 Enterprise (OWL 3):
- `rdd_module`: Motor de listas de precios, horarios, multicompañía e inventarios.
- `rdd_module2`: Reportes PDF de listas con impuestos desglosados.
- `rdd_module3`: Facturación global POS y CFDI 4.0.
- `rdd_module4`: Validación para evitar cobrar líneas con importe o cantidad cero en POS.
- `rdd_module5`: Tickets de Punto de Venta con turnos y QR.
- `pos_uom_multi_price`: Venta multientrega/presentaciones e inventario.
- `pos_verifone_terminal`: Integración de terminal de pago Verifone.
- `pos_restaurant_restiction_and_validation`: Seguridad en caja.

### 2. Módulos Nuevos Creados Específicamente para Odoo 20
1. **`pos_price_checker_calculator`:**
   - Buscador rápido con atajo de teclado **`F4`** en el POS.
   - Calculadora bidireccional de venta a granel: Presupuesto en pesos (\$) $\leftrightarrow$ Gramos / Kilogramos exactos con impuestos incluidos (IVA + IEPS).
   - Detección automática de presentaciones hermanas (Granel vs. Paquete vs. Caja).
   - Inserción directa al ticket con tecla `Enter`. Si el cliente no compra, `Esc` cierra sin alterar el ticket ni requerir autorización.
2. **`pos_card_surcharge_pricelist`:**
   - Conmutación automática a tarifa de tarjeta (+2%) al seleccionar método de pago bancario en la pantalla de cobro.
   - Campo booleano `is_special_td` en `product.pricelist` para catalogar listas de tarjeta.
   - Botón interactivo en el Navbar del POS `[ 💵 Efectivo ] / [ 💳 Tarjeta (+2%) ]`.
3. **`pos_restaurant_restiction_and_validation` (Seguridad y OTP Remoto):**
   - Eliminación del dropdown inseguro que mostraba los nombres de los gerentes en mostrador.
   - Soporte híbrido: **PIN directo en teclado numérico** si el gerente está presente, o **Código OTP de un solo uso por Correo Electrónico** si el gerente está ausente.
   - En cierres de sesión de caja, el correo notifica el **resumen completo del arqueo** (Esperado, Contado, Diferencia).
   - Quema inmediata del código tras su uso y bitácora de auditoría en `manager.approval` y `pos.approval.otp`.
4. **`rdd_pricelist_wizard`:**
   - Asistente para capturar o calcular en bloque los 5 niveles de precios directamente desde la ficha del producto (`product.template`).
5. **Mejoras a `rdd_module`:**
   - Soporte de horarios decimales (`hour_from`, `hour_to`, `schedule_priority`) evaluados en zona horaria local (`America/Mexico_City`).
   - Modelo de monitoreo de incidencias `rdd.pricelist.issue` con vistas, Chatter y Actividades en caso de que una caja no tenga lista asignada.

---

## 🏬 4. ESTRUCTURA DE LISTAS DE PRECIOS EN SUCURSAL SAN JUAN (ODOO 20)

- **Sucursal:** `Sucursal San Juan` (Compañía ID: `6`).
- **Cajas Activas:**
  - `PDV SanJuan Caja 1` (ID: 53)
  - `PDV SanJuan Caja 3*` (ID: 54)
- **Las 5 Listas Activas Disponibles en las Cajas:**
  1. **`PILOTO - REGULAR SAN JUAN` (ID: 69):** Tarifa predeterminada en efectivo para venta regular / menudeo.
  2. **`PILOTO - REGULAR SAN JUAN 2.0` (ID: 73):** Tarifa predeterminada para tarjeta (+2% sobre Regular). Hereda de la lista 69 con `price_discount = -2.0` y `is_special_td = True`.
  3. **`PILOTO - MAYOREO SAN JUAN` (ID: 70):** Tarifa de mayoreo en efectivo (aplica los precios con descuento de mayoreo).
  4. **`PILOTO - MAYOREO SAN JUAN 2.0` (ID: 74):** Tarifa de mayoreo con tarjeta (+2% sobre Mayoreo). Hereda de la lista 70 con `price_discount = -2.0` y `is_special_td = True`.
  5. **`PILOTO - L1 PDVS SAN JUAN` (ID: 95):** Tarifa especial de mostrador con precios históricos de Odoo 18.

---

## 📦 5. PRODUCTOS PILOTO ACTUALMENTE CONFIGURADOS EN ODOO 20

Se crearon 10 productos piloto separando presentación en empaque de presentación a granel para probar la calculadora y las listas:

| Código | ID O20 | Nombre | Costo AVCO | ListPrice Base | Ref. Odoo 18 |
| :--- | :---: | :--- | :---: | :---: | :--- |
| `PILOT-CLBO-PAQ` | 5844 | CHOC BOCADIN PAQUETE 50 PZS | \$47.70 | \$59.63 | `CLBO` (1749) |
| `PILOT-CLBO-GNL` | 5845 | CHOC BOCADIN A GRANEL | \$47.70 | \$159.00 | `CLBO` (1749) |
| `PILOT-GOPAWN-PAQ` | 5846 | GOMA JOVY WORMS NEON BOLSA 1 KG | \$69.15 | \$106.38 | `GOPAWN` (4193) |
| `PILOT-GOPAWN-GNL` | 5847 | GOMA JOVY WORMS NEON A GRANEL | \$69.15 | \$153.67 | `GOPAWN` (4193) |
| `PILOT-SUCCA-PAQ` | 5848 | SURTIDO COLOMBINA BOLSA 1 KG | \$45.09 | \$60.12 | `SUCCA` (136) |
| `PILOT-SUCCA-GNL` | 5849 | SURTIDO COLOMBINA A GRANEL | \$45.09 | \$100.20 | `SUCCA` (136) |
| `PILOT-PACO-PAQ` | 5850 | PASTILLA CORAZON CONFETI BOLSA 1 KG | \$59.29 | \$84.70 | `PACO` (1226) |
| `PILOT-PACO-GNL` | 5851 | PASTILLA CORAZON CONFETI A GRANEL | \$59.29 | \$131.75 | `PACO` (1226) |
| `PILOT-BOTCEN-PAQ` | 5852 | BOTANA CACAHUATE ENCHIL BOLSA 900 G | \$58.67 | \$83.81 | `BOTCEN` (719) |
| `PILOT-BOTCEN-GNL` | 5853 | BOTANA CACAHUATE ENCHIL A GRANEL | \$58.67 | \$136.44 | `BOTCEN` (719) |
| *(Y los 5 base: `CLBO`, `GOPAWN`, `SUCCA`, `PACO`, `BOTCEN`)* |

### Matriz de Precios Actual Comprobada:
- **Pastilla Corazón Confeti:** Regular = **\$84.70**, Regular Tarjeta = **\$86.39**, Mayoreo = **\$74.26**, Mayoreo Tarjeta = **\$75.75**, L1 PDVS = **\$65.88**.
- **Choc Bocadín:** Regular = **\$59.63**, Regular Tarjeta = **\$60.82**, Mayoreo = **\$59.62**, L1 PDVS = **\$53.00**, Granel = **\$159.00 / Kg**.
- **Goma Jovy Worms:** Regular = **\$106.38**, Volumen (8 pzas) = **\$92.20**, Granel = \$153.67 (base), \$115.25 (250g), \$104.78 (500g).

---

## 🚀 6. GUÍA PASO A PASO PARA CODEX: TAREA DE BÚSQUEDA Y CONFIGURACIÓN

Codex debe seguir este procedimiento:

### Paso 1: Buscar en Odoo 18 los productos candidatos
1. **Buscar un producto con múltiples tramos de GRANEL:**
   - En Odoo 18, buscar en `product.pricelist.item` registros donde `pricelist_id in (17, 63)` (L3 y L3 Mayoreo) que tengan reglas para el mismo `product_tmpl_id` con múltiples `min_quantity` menores a 1 (ej: 0.01, 0.1, 0.2, 0.25, 0.5, 1.0).
   - Ejemplo de script de búsqueda en Odoo 18:
     ```python
     # Buscar templates con más de 3 reglas fraccionales de cantidad
     items = models.execute_kw(db, uid, password, 'product.pricelist.item', 'search_read',
         [[('pricelist_id', '=', 17), ('min_quantity', '<', 1.0), ('min_quantity', '>', 0.0)]],
         {'fields': ['product_tmpl_id', 'min_quantity', 'price_discount', 'fixed_price', 'compute_price']})
     ```
2. **Buscar un producto con múltiples tramos de PIEZAS por volumen:**
   - Buscar productos con reglas en cantidades enteras escalonadas (ej: `min_quantity` = 1, 5, 10, 20 o similar).

### Paso 2: Extraer el costo y precios efectivos en Odoo 18
- Para cada producto candidato encontrado, obtener su costo (`standard_price`), su UoM y los precios calculados en `L3`, `L3 MAYOREO`, `L3 2.0` y `L1 PDVS`.

### Paso 3: Crear los productos piloto en Odoo 20
- En Odoo 20 (`rddv20v1_20`), crear el producto plantilla (`product.template`):
  - Código: `PILOT-<CODIGO>-PAQ` o `PILOT-<CODIGO>-GNL`.
  - Asignar el `standard_price` con el costo AVCO obtenido.
  - Asignar el `list_price` con el precio de venta regular.
  - Asignar la unidad de medida (`uom_id`) adecuada (Kg para granel, Paquete/Pieza para empaque).

### Paso 4: Agregar las reglas en las 5 listas de San Juan en Odoo 20
- En **`PILOTO - REGULAR SAN JUAN` (69)**: Crear las reglas con `compute_price = 'fixed'` para cada tramo de cantidad (`min_quantity`).
- En **`PILOTO - MAYOREO SAN JUAN` (70)**: Crear las reglas con los precios de mayoreo correspondientes a cada tramo.
- En **`PILOTO - L1 PDVS SAN JUAN` (95)**: Crear las reglas de mostrador especial si difieren.
- Las listas `73` (`REGULAR 2.0`) y `74` (`MAYOREO 2.0`) ya heredan automáticamente aplicando el **+2%**.

### Paso 5: Ejecutar la Verificación y Validar
- Ejecutar un script de prueba que invoque `pl._get_product_price(product, qty)` para cada tramo de cantidad en las 5 listas de precios.
- Imprimir la tabla de resultados para que el usuario pueda cotejar los precios contra Odoo 18.

---

## 📂 7. UBICACIÓN DE SCRIPTS ÚTILES EN ESTE WORKSPACE

- Script de consulta O18: `/home/erik/.gemini/antigravity/brain/b92d05e7-ec85-401d-bbea-c96d4ee84bfd/scratch/calc_prices.py`
- Script de configuración piloto O20: `/home/erik/.gemini/antigravity/brain/b92d05e7-ec85-401d-bbea-c96d4ee84bfd/scratch/configure_pilot_pricelists.py`
- Script de verificación de precios O20: `/home/erik/.gemini/antigravity/brain/b92d05e7-ec85-401d-bbea-c96d4ee84bfd/scratch/verify_all_pricelists.py`
- Documento de pruebas y bitácora: [walkthrough.md](file:///home/erik/.gemini/antigravity/brain/b92d05e7-ec85-401d-bbea-c96d4ee84bfd/walkthrough.md)
