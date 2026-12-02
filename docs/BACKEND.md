# Backend v0.3

## Database
For a fresh DB: set DATABASE_URL and run python -m alembic upgrade head, then create a firm using the CLI. Do not run init-db beforehand. Existing v0.2 DB: back up, inspect schema against baseline, and only after exact verification stamp 0001 then upgrade head. Never stamp an unknown DB. Baseline uses the named model tables; future changes require explicit immutable revisions. Migration v0.3 adds tables, does not infer historical case assignments. Admin must assign lawyers before they can access legacy cases.

## Endpoints
Bearer token from /api/login unless portal-specific.
- GET/POST /api/cases/{id}/members, DELETE /api/cases/{id}/members/{user_id}: admin-only assignment.
- GET/POST /api/cases/{id}/documents: raw PDF, PNG or JPEG upload, query filename and optional previous_id; 10 MiB maximum. GET /api/documents/{id}/download. Requires DOCUMENT_ENCRYPTION_KEY (Fernet key, generate locally with python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"). Back up key separately. File signatures are not malware scanning; keep downloads as attachments.
- GET/POST /api/legal/sources; PATCH /api/legal/sources/{id}: firm-curated references, search only human-marked reviewed records. No automated legal verification.
- GET/POST /api/cases/{id}/drafts; PUT /api/drafts/{id}; PATCH /api/drafts/{id}/status: manual editing and review. Modification resets review.
- GET/POST /api/intakes: consultation notes, transcription consent flag (not audio recording).
- GET /api/agenda/upcoming: manual deadlines and overdue list in Bolivia time.
- POST /api/cases/{id}/portal: admin supplies approved public message, returns one expiring bearer token. GET /api/portal/status with that token only, DELETE /api/portal/grants/{id} revokes. No confidential case data exposed by this endpoint.

## Security boundary
Admins see all cases in their firm, lawyers only assigned cases; assistants do not see cases. Client directory remains shared inside each firm. Intake records are visible to their author and firm admins. Documents encrypted at rest; other database fields require infrastructure-level encryption. Prototype uses local key; key management, malware scanning, request rate limiting, MFA, operational backups and audit retention remain necessary. Do not use real client data yet.

## Not yet integrated
AI generation/RAG, OCR, audio transcription, official corpus ingestion, conflict screening, external notification delivery, WhatsApp, billing subscriptions, secure production deployments, and frontend for new endpoints. The portal endpoint is a limited status-sharing API, not a complete customer account system.
