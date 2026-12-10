# Retirada temporal de PUC

Módulo de transición para RDD 20. No debe permanecer instalado como una dependencia del núcleo. El núcleo depende de Odoo; este módulo depende de rdd_module, nunca al revés.

## Secuencia probada

1. Respaldar base y valores PUC. Preparar un addon_path aislado con rdd_module original y rdd_puc_retirement.
2. Instalar rdd_puc_retirement. El pre_init_hook traslada XMLID de vista, grupo, categoría, privilegio y dos crons; conserva identidades y datos. Los campos compartidos se registran bajo ambos módulos. Los crons PUC se desactivan.
3. Usar el rdd_module separado de esta entrega y actualizarlo, manteniendo el módulo temporal instalado. Se retiran únicamente PUC, sus loaders y su JavaScript. Verificar propiedad de los diez campos exclusivamente en rdd_puc_retirement y checksum de valores conservado.
4. Desinstalar rdd_puc_retirement mediante la acción nativa de Odoo. Sus campos almacenados y valores desaparecen; se conservan productos y documentación financiera. No sustituye una copia de seguridad.
5. Verificar carga del POS, F4, presupuesto, precios, impuestos, herencia tarjeta y acceso por sucursal. Vaciar/refrescar caché del POS después del cambio.

Validado exclusivamente en rddv20v1_tiers_test. No aplicar en otra base copiando los scripts sin adaptar y revisar el procedimiento. Reinstalar el módulo no recupera automáticamente valores PUC ya eliminados: requieren el respaldo.

Los precios fuera de los tramos piloto que antes usaban PUC pueden cambiar al pasar al costo estándar. La validación de pilotos no certifica por sí sola la homologación de todo el catálogo histórico.

Ver docs/puc_retirement/RESULTADO.md y scripts de QA para evidencias, límites y configuración temporal de empleados utilizada en la prueba visual.
