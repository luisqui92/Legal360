# Procesamiento documental y preparación jurídica

- POST /api/documents/{id}/extract encola extracción de texto de PDF. No se llama a servicios externos.
- python -m legal360.worker procesa un trabajo. Ejecutar en un proceso aislado con límite de memoria, tiempo, CPU y sin red. El parser no es un sandbox. No se ha desplegado un worker automático.
- GET /api/cases/{id}/jobs, GET /api/jobs/{id}, GET /api/jobs/{id}/result. Resultados cifrados, paginación y permisos por expediente.
- PDF de hasta 100 páginas, 300000 caracteres extraídos; imágenes y PDF escaneados requieren OCR externo/local todavía no instalado. Los trabajos interrumpidos pueden permanecer running: recuperación operativa pendiente.
- POST /api/cases/{id}/research-packet recibe question, facts y source_ids de fuentes revisadas. Prepara contexto con referencias, no invoca IA ni genera asesoramiento.
- Migración 0003 agrega la cola. No se deben enviar datos a proveedores de IA sin contrato, autorización, política de retención y revisión de privacidad.
