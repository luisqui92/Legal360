# Instalación local piloto (Windows CMD)

    git clone https://github.com/luisqui92/Legal360.git
    cd Legal360
    py -3 -m venv .venv
    .venv\Scripts\activate.bat
    python -m pip install -r requirements.txt
    python -m alembic upgrade head
    python -m legal360.cli create-firm --slug demo --name "Bufete Demo" --email admin@example.com --admin "Administrador"
    python -m uvicorn legal360.app:app --host 127.0.0.1 --port 8010

Abrir http://127.0.0.1:8010. No utilizar datos reales. Para documentos configurar DOCUMENT_ENCRYPTION_KEY de forma segura; ver BACKEND.md. Para una base anterior no ejecutar migraciones sin verificar el baseline.

Pruebas: instalar requirements-dev.txt y ejecutar python -m pytest -q.
Ver BACKEND.md y PROCESSING.md. Interfaz aún no incluye los endpoints nuevos.
