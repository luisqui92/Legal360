# Instalación local (Windows CMD)

Desde una carpeta de trabajo:

    git clone https://github.com/luisqui92/Legal360.git
    cd Legal360
    py -3 -m venv .venv
    .venv\Scripts\activate.bat
    python -m pip install -r requirements.txt
    python -m legal360.cli init-db
    python -m legal360.cli create-firm --slug demo --name "Bufete Demo" --email admin@example.com --admin "Administrador"
    python -m uvicorn legal360.app:app --host 127.0.0.1 --port 8010

Abrir http://127.0.0.1:8010. Crear una contraseña propia en el asistente CLI. No utilizar datos reales.

Pruebas: instalar requirements-dev.txt y ejecutar python -m pytest -q.

La versión 0.2 requiere una base nueva de prueba. No ejecutar create_all como migración de una base existente: no modifica las tablas previas. Se necesita Alembic y una migración explícita antes de actualizar cualquier instalación persistente.

Para PostgreSQL se prevé DATABASE_URL=postgresql+psycopg://...; todavía debe verificarse en CI. No almacenar la cadena de conexión en Git.

## Antes de producción

Repositorio privado; HTTPS; limitación de intentos de login; MFA; permisos por expediente y asignación a equipos; política de retención, cifrado y copias de seguridad verificadas; revisión de dependencias y seguridad; auditoría de acceso y pruebas PostgreSQL. No exponer el servicio piloto a Internet.

Las fechas de agenda son manuales y no constituyen cómputo legal. Las referencias de pruebas no contienen archivos. Los honorarios son un registro interno en centavos de boliviano, no facturación fiscal ni contabilidad completa. IA jurídica, OCR, almacenamiento documental, WhatsApp y portal de clientes pendientes.
