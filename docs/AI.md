# Motor jurídico v0.5

Desactivado por defecto. Configurar únicamente en entorno autorizado:
- LEGAL360_AI_ENABLED=true
- LEGAL360_AI_PROVIDER=openai
- LEGAL360_AI_MODEL: nombre del modelo habilitado en el proyecto
- OPENAI_API_KEY y DOCUMENT_ENCRYPTION_KEY: secretos fuera de Git.

API: GET/PUT /api/ai/policy (admin, cupo mensual por cantidad de solicitudes). POST /api/cases/{id}/ai/jobs: task (analisis, cronologia, contradicciones, pruebas, memorial, demanda), question, facts opcional, source_ids (1 a 5 fuentes revisadas), extraction_ids (hasta 3 del caso), external_processing_authorized=true. El permiso es declaración del usuario, no prueba legal de consentimiento. Límite de 60000 bytes de material y 2400 tokens máximos de salida. El cupo contabiliza solicitudes encoladas aunque fallen; no es un presupuesto monetario ni un límite total de tokens.

Ejecutar python -m legal360.ai_worker para procesar un trabajo. El adaptador usa Responses API, store=false, sin herramientas ni reintentos, con salida JSON estructurada. store=false no implica ausencia de retención del proveedor. Solo se envían materiales elegidos explícitamente, no todo el expediente. Los datos quedan cifrados localmente en la cola, incluidos resultados.

GET /api/cases/{id}/ai/jobs, GET /api/ai/jobs/{id}, GET /api/ai/jobs/{id}/result. POST /api/ai/jobs/{id}/draft convierte el texto propuesto en borrador no aprobado. Exportación exige revisión por el abogado.

La validación exige cita textual exacta de fuentes seleccionadas para hallazgos marcados como fundamento y rechaza identificadores/citas inventados. No verifica semántica, exhaustividad, vigencia jurídica, ni todos los enunciados del resumen o borrador. Requiere corpus boliviano real curado por profesionales, evaluación de calidad y revisión humana. No se realizó llamada externa real durante las pruebas; el adaptador se simula. No hay OCR, transcripción ni entrega automática. No utilizar datos reales aún. Implementar recuperación de trabajos interrumpidos, límites monetarios, borrado/retención y gestión segura de claves antes de producción.
