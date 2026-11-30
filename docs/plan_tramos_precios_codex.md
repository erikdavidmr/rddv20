# 📋 PLAN DE TRABAJO TÉCNICO PARA CODEX

**Estado: cinco fases ejecutadas.** Versión 20.0.1.2.0, código `ceffd8b`, 20 pruebas aprobadas y pilotos importados sin cambios de precio. [Resultado y límites](VALIDACION_TRAMOS_PRECIOS.md).

## Matriz Simplificada de Tramos de Precio por Producto y Sincronización Automática con Listas de Precios

**Fecha:** 29 de noviembre de 2026  
**Autor:** Antigravity (Google DeepMind)  
**Ejecutor:** Codex  
**Módulo Objetivo:** `rdd_pricelist_wizard` (ubicado en `/home/erik/OdooProyectos/Odoo20e/rddv20_repo/rdd_pricelist_wizard`)  
**Instancia Destino:** Odoo 20 Enterprise (`rddv20v1-odoo`, DB: `rddv20v1_20`, Servidor: `74.208.141.204`)  

---

## 🎯 1. ANTECEDENTES Y RESPUESTAS CLAVE DE NEGOCIO

### ¿Por qué surge este requerimiento?
En el catálogo de Odoo 18 existen cientos de productos que tienen precios escalonados:
- **Por piezas:** 1 pieza (\$100.00), 5 piezas (\$95.00 c/u), 10 piezas (\$90.00 c/u), 20 piezas (\$85.00 c/u)...
- **Por granel:** 100g (\$15.00), 250g (\$35.00), 500g (\$65.00), 1kg (\$120.00)...

### Pregunta 1: ¿A nivel de base de datos se requiere una línea por cada cantidad?
**SÍ.** En el motor relacional de Odoo (`product.pricelist.item`), el cálculo de precios por volumen depende del campo `min_quantity`. Para que el motor sepa cobrar distinto a partir de 1, 5, 10 o 20 unidades, deben existir esos registros en la base de datos.

### Pregunta 2: ¿El usuario debe capturar esas líneas manualmente en las listas de precios?
**NO, NUNCA.** Ir a 5 listas de precios a dar de alta 4 renglones por producto significaría crear 20 renglones a mano por cada producto nuevo. Eso genera errores humanos, lentitud e inconsistencia de márgenes.

### Pregunta 3: ¿Comprar un módulo de la Odoo Store o extender nuestra solución?
**RECOMENDACIÓN:** Extender nuestro módulo propio **`rdd_pricelist_wizard`**.  
Los módulos de terceros de la store para Odoo 20:
- No están adaptados a las particularidades de `pos_card_surcharge_pricelist` (+2% dinámico en listas 2.0).
- Suelen inyectar código pesado en el POS frontend, alentando la carga de cajas.
- `rdd_pricelist_wizard` ya tiene la estructura base, el control de márgenes con respecto al costo estándar AVCO (`standard_price`), y la lógica limpia de Odoo 20.

---

## 🏗️ 2. ARQUITECTURA DE LA SOLUCIÓN PROPUESTA

```
                           +----------------------------------------+
                           |     product.template (Ficha Producto)  |
                           +----------------------------------------+
                           |  Pestaña: "Tramos y Niveles de Precio"  |
                           |                                        |
                           |  [Cant. Min] [Lista]   [Precio] [Margen]|
                           |    1.00      Regular    $100.00   30.0%|
                           |    5.00      Regular    $ 95.00   26.3%|
                           |   10.00      Regular    $ 90.00   22.2%|
                           |    1.00      Mayoreo    $ 88.00   20.5%|
                           |    3.00      Mayoreo    $ 82.00   14.6%|
                           +----------------------------------------+
                                              │
                                              │ (Auto-Sync al Guardar / Botón)
                                              ▼
                           +----------------------------------------+
                           |         product.pricelist.item         |
                           |      (Motor Nativo de Odoo 20)         |
                           +----------------------------------------+
                           |  Genera / actualiza automáticamente:   |
                           |  - Reglas en PILOTO - REGULAR SAN JUAN |
                           |  - Reglas en PILOTO - MAYOREO SAN JUAN |
                           |  - Reglas en PILOTO - L1 PDVS SAN JUAN |
                           |  (Las listas 2.0 heredan con +2% auto) |
                           +----------------------------------------+
```

---

## 📝 3. ESPECIFICACIÓN DETALLADA POR FASES PARA CODEX

### FASE 1: Modelo de Tramos de Precios (`rdd.product.price.tier`)
Crear un nuevo modelo en `rdd_pricelist_wizard/models/product_price_tier.py`:

1. **Campos del modelo:**
   - `product_tmpl_id`: `fields.Many2one('product.template', string='Producto', required=True, ondelete='cascade')`
   - `pricelist_id`: `fields.Many2one('product.pricelist', string='Lista de Precios', required=True)`
   - `min_quantity`: `fields.Float(string='Cant. Mínima', default=1.0, required=True, digits='Product Unit of Measure')`
   - `price`: `fields.Float(string='Precio Venta', required=True, digits='Product Price')`
   - `cost_price`: `fields.Float(string='Costo AVCO', related='product_tmpl_id.standard_price', readonly=True, digits='Product Price')`
   - `margin`: `fields.Float(string='Margen (%)', compute='_compute_margin', store=True, readonly=True)`
   - `currency_id`: `fields.Many2one(related='product_tmpl_id.currency_id', readonly=True)`
   - `company_id`: `fields.Many2one(related='product_tmpl_id.company_id', store=True)`

2. **Cálculo del margen:**
   ```python
   @api.depends('price', 'product_tmpl_id.standard_price')
   def _compute_margin(self):
       for tier in self:
           cost = tier.product_tmpl_id.standard_price or 0.0
           if tier.price > 0:
               tier.margin = round(((tier.price - cost) / tier.price) * 100.0, 2)
           else:
               tier.margin = 0.0
   ```

3. **Restricción de unicidad (`_sql_constraints`):**
   Un producto no puede tener dos precios para la misma lista y la misma cantidad mínima.
   ```python
   _sql_constraints = [
       ('product_pl_qty_unique', 'unique(product_tmpl_id, pricelist_id, min_quantity)',
        'Ya existe un precio configurado para esa misma cantidad y lista de precios en este producto.')
   ]
   ```

---

### FASE 2: Extensión y Hook en `product.template`
Modificar `rdd_pricelist_wizard/models/product_template.py`:

1. **Agregar campo One2many:**
   ```python
   price_tier_ids = fields.One2many(
       'rdd.product.price.tier',
       'product_tmpl_id',
       string='Tramos de Precios',
       copy=True,
   )
   ```

2. **Método de sincronización hacia `product.pricelist.item`:**
   Implementar `_sync_price_tiers_to_pricelists()`:
   - Identificar todas las listas afectadas por los tramos del producto.
   - Para cada regla en `price_tier_ids`, buscar si existe un `product.pricelist.item` correspondiente (`product_tmpl_id == self.id`, `pricelist_id == tier.pricelist_id.id`, `min_quantity == tier.min_quantity`).
   - Si existe: actualizar `fixed_price = tier.price` y asegurar `compute_price = 'fixed'`.
   - Si no existe: crearlo con `applied_on = '1_product'`, `compute_price = 'fixed'`, etc.
   - **Limpieza de huérfanos:** Si existían reglas anteriores en esas listas para ese producto con cantidades que ya no están en `price_tier_ids`, eliminarlas o desactivarlas para mantener la base de datos limpia.
   - Actualizar el `list_price` del producto con el precio de `min_quantity == 1.0` de la lista Regular.

3. **Ganchos en el ciclo de vida del ORM (`create` y `write`):**
   - Cuando se guarde el formulario de `product.template` y cambien los `price_tier_ids`, invocar automáticamente `_sync_price_tiers_to_pricelists()`.

---

### FASE 3: Vista de Usuario en la Ficha del Producto
Modificar `rdd_pricelist_wizard/views/product_template_views.xml`:

1. **Insertar pestaña (`<page>`) en el notebook de `product.template`:**
   ```xml
   <record id="product_template_form_view_inherit_tiers" model="ir.ui.view">
       <field name="name">product.template.form.inherit.tiers</field>
       <field name="model">product.template</field>
       <field name="inherit_id" ref="product.product_template_only_form_view"/>
       <field name="arch" type="xml">
           <xpath expr="//notebook" position="inside">
               <page string="Tramos y Niveles de Precio" name="price_tiers">
                   <header>
                       <button name="action_sync_price_tiers" 
                               string="Sincronizar a Listas de Precios" 
                               type="object" 
                               class="btn-secondary" 
                               icon="fa-refresh"/>
                   </header>
                   <field name="price_tier_ids">
                       <list editable="bottom" decoration-danger="margin &lt; 10" decoration-warning="margin &gt;= 10 and margin &lt; 20" decoration-success="margin &gt;= 20">
                           <field name="pricelist_id" options="{'no_create': True}"/>
                           <field name="min_quantity"/>
                           <field name="cost_price" optional="show"/>
                           <field name="price"/>
                           <field name="margin" widget="percentage" string="Margen"/>
                       </list>
                   </field>
               </page>
           </xpath>
       </field>
   </record>
   ```

---

### FASE 4: Mantenimiento y Aumentos Masivos (Wizard)
Extender `rdd.pricelist.assign.wizard` o crear `rdd.pricelist.mass.update.wizard`:

1. **Funcionalidad de Aumento Porcentual Masivo:**
   - Seleccionar filtro: por Categoría de Producto (`categ_id`) o selección de productos.
   - Seleccionar Lista de Precios objetivo (o todas).
   - Ingresar porcentaje de aumento (ej. `+5%`).
   - Opción de redondeo (redondear a enteros o a 50 centavos).
   - Al ejecutar:
     - Itera sobre todos los `price_tier_ids` de los productos seleccionados.
     - Aplica la nueva fórmula: `tier.price = round(tier.price * (1 + percent / 100.0), 2)`.
     - Invoca `_sync_price_tiers_to_pricelists()` en cada producto modificado.

---

### FASE 5: Pruebas Automatizadas y Despliegue en Servidor

1. **Pruebas de Verificación Local / Servidor:**
   - Escribir un script de prueba que:
     - Tome el producto `PILOT-PALCOR-GNL/PAQ` o `PILOT-CLBO`.
     - Configure 4 tramos: `1.0 -> $10.00`, `5.0 -> $9.00`, `10.0 -> $8.00`, `20.0 -> $7.00` en `PILOTO - REGULAR SAN JUAN`.
     - Ejecute la sincronización.
     - Verifique mediante `product.pricelist._get_product_price()` que:
       - Cantidad 1 devuelva \$10.00
       - Cantidad 5 devuelva \$9.00
       - Cantidad 10 devuelva \$8.00
       - Cantidad 20 devuelva \$7.00
       - En la lista `PILOTO - REGULAR SAN JUAN 2.0` devuelva automáticamente los precios con el +2%.

2. **Despliegue en el Servidor (`74.208.141.204`):**
   - Actualizar el módulo con Odoo CLI:
     ```bash
     ssh root@74.208.141.204 "docker exec rddv20v1-odoo odoo -u rdd_pricelist_wizard -d rddv20v1_20 --http-port 8099 --stop-after-init"
     ```
   - Reiniciar el contenedor si es necesario:
     ```bash
     ssh root@74.208.141.204 "docker restart rddv20v1-odoo"
     ```

3. **Control de Versiones:**
   - Incrementar la versión en `__manifest__.py` a `20.0.1.2.0`.
   - Realizar `git add`, `git commit` y `git push origin main`.

---

## 🔒 4. RECORDATORIOS DE SEGURIDAD Y ENTORNO
- **Credenciales:** Leer de `/home/erik/OdooProyectos/Odoo20e/accesos_rddv20v1` y `/home/erik/OdooProyectos/Odoo20e/accesos_instancia_base1`. No escribir contraseñas en logs ni terminal.
- **Evitar colisión de puerto 8069:** Al correr comandos `odoo -u`, usar siempre `--http-port 8099` para no chocar con el proceso en segundo plano.
- **Mantener integridad:** No tocar `/home/erik/OdooProyectos/Odoo20e/rddv18` (es solo lectura de referencia).
