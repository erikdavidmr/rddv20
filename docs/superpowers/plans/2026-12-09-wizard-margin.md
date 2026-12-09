# Margen y experiencia de captura del asistente

Alcance autorizado: corregir porcentaje, permitir precio o margen con la fórmula histórica O18 y simplificar configuración. No convertir reglas fijas en fórmulas dinámicas ni desplegar en la base principal en esta tarea.

Fórmula contrastada con rddv18/rdd_module/models/pricelist.py: precio = costo / (1 - margen / 100); margen = (precio - costo) / precio * 100. Se conserva costo estándar por compañía. La captura usa puntos porcentuales (20 significa 20%).

1. Escribir regresión ORM con los cuatro pilotos, cálculo ida/vuelta, promoción, mayoreo, margen inválido, costo cero y permisos de formato. Ejecutar y observar fallos antes de corregir.
2. Añadir selector precio/margen, sincronización en onchange y servidor; eliminar widget percentage que multiplica por 100. Validar límites y cantidades antes de guardar.
3. Ordenar la vista en producto/costo, modo de captura, destinos, regular y opciones; desactivar mayoreo por defecto y explicar alcance y fórmula.
4. Actualizar guía HTML con ejemplos y límites. Actualizar solo el clon de QA, ejecutar regresiones anteriores y nuevas, revertir cambios de precios piloto y comprobar restauración.
5. Documentar resultados y cualquier limitación. Entregar cambios locales revisables, sin commit/push o despliegue principal solicitados en este turno.
