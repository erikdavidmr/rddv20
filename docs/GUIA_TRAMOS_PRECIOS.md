# Captura de tramos y mantenimiento masivo

En la ficha del producto, abra **Tramos y Niveles de Precio**. Esta pestaña y los cambios de precio requieren permisos de administración de productos.

1. Trabaje en la compañía del producto. Para un producto compartido, seleccione la compañía de referencia de costo en cada tramo.
2. Si el producto ya tiene reglas, use **Cargar reglas existentes**. En San Juan importa las reglas fijas permanentes de Regular, Mayoreo y L1 PDVS, conservando sus IDs y precios. No importa reglas por variante, fecha o UDM especial, ni convierte fórmulas de forma masiva.
3. Capture lista de efectivo, cantidad mínima y **precio unitario antes de impuestos**. Cantidad y precio usan la UDM del producto: en granel, kg y precio por kg; en paquete, unidades y precio por paquete. El precio de un tramo se aplica a toda la cantidad, no solo a su excedente.
4. Guarde. Crear, editar o borrar un tramo sincroniza su regla nativa. **Sincronizar a listas** permite repetir el proceso sin duplicados. Solo se elimina la regla vinculada al tramo que se borra; no se limpian reglas ajenas.

Por ejemplo: 1 paquete $100; desde5 $95 cada uno; desde10 $90; desde20 $85. Para granel, 250g se capturan como cantidad0.25, con el precio de un kilogramo para ese tramo. Use un tramo inicial0 o0.001 si debe cubrir desde un gramo: por debajo del primer umbral Odoo utiliza sus reglas de respaldo/precio de catálogo.

La **Lista Regular de referencia** determina cuál tramo de cantidad1 actualiza el precio de catálogo. Si su moneda difiere, se convierte a la moneda del producto con el tipo de cambio actual de la compañía del tramo. Los márgenes usan standard_price de esa compañía, convertido a la moneda de la lista; no usan campos PUC. El margen se calcula sobre venta, antes de impuestos. Esto no cambia el método de costeo ni elimina PUC de otros módulos.

Las listas de tarjeta no admiten captura en la matriz: conservan sus reglas heredadas. En San Juan el recargo actual es +2%. Los importes unitarios finalmente cobrados se redondean con la precisión de precios de Odoo.

## Aumentos o descuentos por lote

Desde el producto, use **Actualizar por lote**. Desde la lista de productos también está disponible en **Acción → Actualizar tramos por lote**.

Seleccione productos, categoría (incluye subcategorías) o marca; compañía; listas opcionales; porcentaje; y redondeo a centavos, $0.50 o enteros. El catálogo de marcas es opcional y empieza vacío. Puede crearlo desde el campo Marca de la ficha del producto.

Primero pulse **Generar vista previa**. La tabla muestra producto, lista, umbral y precios anterior/nuevo. **Aplicar precios revisados** confirma únicamente esa selección. Si cambian filtros o tramos después de generar la vista, se requiere otra vista previa. No se aplica dos veces el mismo aumento desde la misma vista.

El mantenimiento opera sobre los tramos capturados/importados; no sobre reglas históricas que no pertenezcan a la matriz. Las listas de tarjeta reciben automáticamente el resultado de sus listas base, sin crear reglas adicionales por producto.

Después de modificar precios, recargue las sesiones POS para que obtengan las reglas actualizadas. No se añade un mecanismo de actualización instantánea de cajas ya abiertas.
