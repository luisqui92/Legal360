# Operaciones jurídicas v0.4
- Partes y contrapartes por caso: GET/POST /api/cases/{id}/parties.
- POST /api/conflicts/search: solo administrador; coincidencia exacta normalizada de nombre o identificación en el despacho. Directorio histórico limitado a 10000 registros por búsqueda; resultados truncados explícitamente. No equivale a una evaluación ética completa.
- GET/POST /api/cases/{id}/conflict-reviews: decisión manual con justificación y autor. No bloquea automáticamente la apertura de casos.
- GET /api/drafts/{id}/export?format=docx (o txt): solo borradores revisados; no firma, presenta ni certifica escritos.
- python -m legal360.reminders crea avisos internos idempotentes para fechas manuales en los próximos siete días o vencidas. Debe invocarse desde un scheduler externo. No envía correo ni WhatsApp. No calcula plazos legales. GET /api/notifications?unread=true y PATCH /api/notifications/{id}/read.
- No se han integrado OCR, IA generativa, suscripciones ni entrega externa; aún se requiere escalabilidad de la búsqueda y la cola, revisión de permisos y despliegue seguro.
