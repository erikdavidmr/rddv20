# Corrección F4 por cantidad y presupuesto

Objetivo: que los importes F4 coincidan con el motor Odoo en granel y paquetes de GOMLN/PALCOR, con impuestos y cinco listas.

Diseño: un método público de cotización por cantidad/presupuesto consulta `_get_product_price` y `compute_all`. Para invertir presupuesto se reúnen los umbrales aplicables del producto/categoría y las listas heredadas. Se busca por separado la mayor cantidad comprable en cada intervalo: los totales pueden bajar al cambiar de tramo. La precisión es 0.001 para peso y 1 para piezas; nunca se excede el presupuesto monetario redondeado. La interfaz espera la última respuesta, invalida respuestas antiguas y bloquea insertar resultados pendientes o fallidos. Agregar al ticket vuelve a verificar cantidad/lista antes de insertar.

Alternativas descartadas: duplicar el cálculo de listas en JavaScript produciría diferencias con los overrides del servidor; búsqueda binaria global presupone totales monótonos y falla ante descuentos por cantidad.

1. Escribir pruebas de regresión ejecutables con el ORM y los pilotos existentes: pesos rápidos, cantidades antes/en/después de umbrales, presupuesto con descuentos, impuestos y tarjeta. Ejecutarlas contra la versión actual y guardar fallos.
2. Corregir `models/product_product.py`: cotización central, umbrales heredados, inversión por intervalos y pesos rápidos calculados individualmente. Añadir pruebas para validación de entradas y lista sin escalones.
3. Corregir `static/src/app/price_calculator_popup/price_calculator_popup.js` y XML: cotización asíncrona, respuestas fuera de orden, errores y bloqueo durante cálculo; recotizar antes de insertar.
4. Ejecutar regresiones ORM contra el candidato sin desplegar, pruebas JavaScript con respuestas fuera de orden, revisión y verificación de diferencias.
5. Respaldar la instancia de pruebas, desplegar el commit en rama dedicada, actualizar solo el módulo y verificar de nuevo pilotos, servicio y assets. Documentar el alcance y cualquier limitación de navegador.
