# Medical Center

Base de infraestructura local para el Medical Center. El objetivo de esta fase es disponer de un entorno reproducible, seguro y documentado antes de implementar la lógica de negocio.

## Alcance de esta fase

En esta fase **solo se inicia y valida la red interna y la base PostgreSQL compartida**. El proyecto Compose arranca únicamente el servicio `postgres`, crea la red interna `medical-center-internal`, el volumen persistente `postgres_data` y las tres bases aisladas `auth_db`, `users_db` y `doctors_db` con sus credenciales dedicadas.

No se inician ni se validan en esta fase el servicio de autenticación, el servicio de usuarios, el servicio de doctores, el gateway ni el frontend. Esos componentes pertenecen a ramas posteriores. Tampoco se incluyen APIs, modelos ORM, migraciones, esquemas de negocio, datos semilla ni endurecimiento de producción.

## Características principales

- Una red interna de Docker Compose sin exposición al host; no se publican puertos al host.
- Un único servidor PostgreSQL compartido con aislamiento lógico por base de datos y credenciales mínimas por servicio.
- Tres bases fijas por convención: `auth_db`, `users_db` y `doctors_db`.
- Volumen persistente `postgres_data`; el apagado normal y la limpieza por fallo no eliminan datos.
- Plantilla de entorno versionada `.env.example`; el archivo local `.env` y los secretos reales no se versionan.
- Arranque mediante el script opcional `scripts/start.py` o mediante los mismos pasos manuales documentados.

## Requisitos previos

- Git.
- Docker Engine o Docker Desktop con el daemon en ejecución.
- Docker Compose v2 disponible mediante `docker compose version`.
- Python 3.12 o superior para ejecutar el script opcional; el script usa solo la biblioteca estándar y no requiere crear un entorno virtual para arrancar la infraestructura.

## Inicio rápido

1. Copiar la plantilla de entorno:

   ```powershell
   Copy-Item .env.example .env
   ```

   En shells POSIX:

   ```sh
   cp .env.example .env
   ```

2. Editar `.env` y reemplazar todos los placeholders `change_me_*` por contraseñas locales distintas. Revisar las reglas completas en [Configuración](docs/configuracion.md).

3. Arrancar la base con el script opcional desde la raíz del repositorio:

   ```text
   python scripts/start.py
   ```

   También se puede indicar otro archivo de entorno con `--env-file PATH`.

4. Comprobar que el script termina con código `0` y que PostgreSQL queda en estado `healthy` en un máximo de **60 segundos**. El arranque manual equivalente está documentado en [Operación](docs/operacion.md).

## Orden obligatorio de activación futura

El orden de activación para las siguientes fases es obligatorio:

1. **Base de datos**: PostgreSQL debe estar `healthy`; en esta fase es el único grupo que se inicia.
2. **Servicios internos**: autenticación, usuarios y doctores.
3. **Gateway**.
4. **Frontend**.

Cada componente debe alcanzar el estado `healthy` en un máximo de **60 segundos** antes de iniciar el siguiente grupo. Si un componente falla o supera ese límite, el arranque debe abortar, limpiar los recursos iniciados en el intento, preservar los datos persistidos y no iniciar grupos posteriores. El script no reintenta automáticamente.

## Documentación

- [Configuración local](docs/configuracion.md): variables de entorno, placeholders, reglas de validación, provisión inicial, rotación explícita de contraseñas y advertencia sobre eliminación destructiva de volúmenes.
- [Arquitectura](docs/arquitectura.md): topología actual, aislamiento lógico, componentes planificados, orden de activación y límites de alcance.
- [Operación](docs/operacion.md): verificación previa, arranque manual, verificación de salud, apagado, reinicio, limpieza por fallo, diagnóstico y reinicio destructivo.
- [Reglas para colaboradores y agentes](AGENT.md): convenciones de código, arquitectura, seguridad y flujo de trabajo.
- [Especificación de la fase](specs/000-project-configuration/spec.md) y [plan técnico](specs/000-project-configuration/plan.md).

## Seguridad y datos

- No versionar `.env` ni secretos reales; solo se versiona `.env.example` con placeholders.
- Las credenciales administrativas (`POSTGRES_USER` y `POSTGRES_PASSWORD`) son solo para provisión y mantenimiento; no se entregan a los servicios de aplicación.
- Cada rol de servicio es propietario de su base y no puede conectarse a las otras bases ni a la base de mantenimiento.
- La eliminación del volumen `postgres_data` es una acción destructiva explícita y separada del apagado normal o de la limpieza por fallo. Nunca se usa `docker compose down --volumes` en la limpieza rutinaria.

## Contribución

Antes de modificar el repositorio, leer [AGENT.md](AGENT.md). Los identificadores de código se escriben en inglés; los comentarios, docstrings y la documentación principal se escriben en español. Todo cambio debe estar respaldado por una especificación o un plan aprobado.

## Entorno de desarrollo Python (servicios y tests)

El script `scripts/start.py` usa solo la biblioteca estándar y no requiere entorno virtual. Para trabajar en los servicios o ejecutar tests y `ruff`, las dependencias se gestionan desde `pyproject.toml` en un `.venv` local.

En PowerShell, desde la raíz del repositorio:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install fastapi uvicorn pydantic pydantic-settings sqlalchemy alembic "psycopg[binary]" pyjwt argon2-cffi email-validator pytest httpx ruff
```
