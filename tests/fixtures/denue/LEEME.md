# Muestra del DENUE

412 establecimientos reales de la edición 11/2026 del DENUE, en cinco de los 25
archivos que publica el INEGI. Sirven para los tests y para `make demo`.

- Cada ZIP tiene la estructura exacta de la fuente: el CSV en Latin-1 con todos
  los campos entre comillas, el diccionario de datos y los metadatos.
- Hay establecimientos de proveedores que aparecen en la muestra de ComprasMX
  (para que el cruce tenga qué encontrar) y otros tomados al azar, con y sin
  razón social.
- Se vaciaron el teléfono, el correo y la página web. El proyecto no los usa.
- `catalogo.json` es la respuesta del catálogo de descarga masiva, recortada a
  estos archivos. Incluye la edición 05/2026 para probar que se elige la más
  reciente.

Fuente: INEGI, Directorio Estadístico Nacional de Unidades Económicas (DENUE).
