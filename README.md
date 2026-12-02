# LEGAL 360

Plataforma multiempresa de gestión jurídica para abogados, consultorios y bufetes. Proyecto en desarrollo; no utilizar con expedientes reales todavía.

## Arquitectura
FastAPI, SQLAlchemy, PostgreSQL (producción), SQLite (desarrollo), interfaz web. Cada operación debe validar organización y permisos. Nunca versionar credenciales, bases de datos, documentos de clientes ni expedientes.

## Desarrollo
Ver instrucciones de instalación en `docs/SETUP.md` cuando se incorpore el núcleo.

## Hoja de ruta
Núcleo multiempresa; expedientes, actuaciones, agenda y tareas; documentos y pruebas; honorarios; IA jurídica con fuentes verificables y revisión humana; portal del cliente y WhatsApp; auditoría de seguridad, despliegue y copias de seguridad.
