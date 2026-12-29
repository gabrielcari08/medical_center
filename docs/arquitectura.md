# Arquitectura de la base de infraestructura

Este documento describe la topología vigente durante la fase `000-project-configuration`, el modelo de aislamiento de datos y el orden obligatorio para las siguientes ramas. La implementación actual corresponde únicamente a la base de infraestructura local.

## Alcance actual

En esta fase **solo se inicia y valida la red interna y la base PostgreSQL**. El archivo `docker-compose.yml` define exactamente un servicio en ejecución:

| Elemento | Valor actual |
|---|---|
| Proyecto Compose | `medical-center` |
| Servicio en ejecución | `postgres` |
| Imagen | `postgres:17-alpine`, versión mayor fijada |
| Red | `medical-center-internal`, con `internal: true` |
| Volumen de datos | `postgres_data`, montado en `/var/lib/postgresql/data` |
| Script de inicialización | `./infra/postgres/init` montado en solo lectura en `/docker-entrypoint-initdb.d` |
| Puertos publicados al host | Ninguno |
| Endpoint público | Ninguno en esta fase |

El script `infra/postgres/init/create-service-databases.sh` se ejecuta únicamente cuando PostgreSQL inicializa un volumen de datos vacío. Crea los roles y las bases descritas más abajo; en reinicios posteriores con el mismo volumen no vuelve a ejecutarse y no duplica objetos.

## Aislamiento lógico en un servidor compartido

Los tres servicios de datos comparten el mismo servidor PostgreSQL, pero cada uno tiene una base separada y un rol de inicio de sesión dedicado. El aislamiento es lógico, no un clúster independiente por servicio.

| Base de datos | Propietario / rol de inicio de sesión | Uso |
|---|---|---|
| `postgres` | Administrador definido por `POSTGRES_USER` | Mantenimiento y provisión; nunca se entrega a servicios de aplicación |
| `auth_db` | `AUTH_DB_USER`, por defecto `auth_service` | Datos futuros del servicio de autenticación |
| `users_db` | `USERS_DB_USER`, por defecto `users_service` | Datos futuros del servicio de usuarios |
| `doctors_db` | `DOCTORS_DB_USER`, por defecto `doctors_service` | Datos futuros del servicio de doctores |

Reglas de privilegios:

- Cada rol de servicio se crea con `LOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION` y `NOBYPASSRLS`.
- Cada rol es propietario únicamente de su base.
- `CONNECT` se revoca de `PUBLIC` y de los otros roles de servicio en cada base de servicio; solo el rol propietario recibe `CONNECT` en la suya.
- `CONNECT` se revoca de `PUBLIC` y de los tres roles de servicio en la base de mantenimiento `postgres`.
- No se crean enlaces entre bases, extensiones cruzadas, foreign data wrappers ni esquemas compartidos.
- Los nombres de base `auth_db`, `users_db` y `doctors_db` son fijos por convención del proyecto y no se configuran mediante variables de entorno.

Las credenciales administrativas `POSTGRES_USER` y `POSTGRES_PASSWORD` se usan solo para la inicialización y el mantenimiento. Las futuras configuraciones de servicio deben recibir únicamente las variables de su propia base.

## Sin exposición al host

La red `medical-center-internal` tiene `internal: true` y el servicio `postgres` no declara `ports`. Por tanto:

- no se publican puertos al host;
- PostgreSQL no es accesible desde `localhost` ni desde la red del host;
- no existe ningún endpoint HTTP público en esta fase;
- la administración se realiza dentro del contenedor mediante `docker compose exec`.

En fases posteriores, solo el gateway y el frontend podrán exponerse al host cuando existan y sean implementados en sus ramas. Los servicios internos y PostgreSQL deben permanecer en la red privada.

## Componentes planificados para ramas posteriores

Los siguientes componentes están fuera del alcance de ejecución de esta fase y pertenecen a ramas posteriores:

- Servicio de **autenticación** (`auth_db`).
- Servicio de **usuarios** (`users_db`).
- Servicio de **doctores** (`doctors_db`).
- **Gateway** como único punto de entrada público futuro.
- **Frontend** de la aplicación.

Cada servicio futuro será responsable de su propia lógica de negocio, esquema, modelos y migraciones dentro de su base. Deberán respetar la arquitectura y las capas definidas en [AGENT.md](../AGENT.md). En esta fase no se crean directorios `services/`, `gateway/` ni `frontend/`.

También quedan fuera de alcance: APIs, entidades de dominio, casos de uso, DTOs, esquemas de negocio, datos semilla, backups, alta disponibilidad, monitoreo, gestión externa de secretos y recuperación ante desastres.

## Orden obligatorio de activación futura

El orden de activación es obligatorio en todas las fases:

1. **Base de datos**: el servidor PostgreSQL debe estar `healthy`.
2. **Servicios internos**: autenticación, usuarios y doctores.
3. **Gateway**.
4. **Frontend**.

El grupo siguiente no puede iniciarse hasta que todos los componentes requeridos del grupo anterior estén `healthy`. El límite máximo de espera es de **60 segundos por componente**. En esta fase solo se implementa y valida el paso 1: la base de datos.

Si un componente falla, sale antes de estar listo o supera los 60 segundos, el arranque debe abortar, limpiar los recursos iniciados durante el intento, preservar el volumen persistido, informar el componente y la causa sin exponer secretos, no iniciar grupos posteriores y no reintentar automáticamente. La limpieza debe ejecutar `docker compose down` sin `--volumes`.

## Persistencia y ciclo de vida

- Los datos de PostgreSQL se guardan en el volumen nombrado `postgres_data`.
- El apagado normal, el reinicio y la limpieza por fallo conservan el volumen y, por tanto, los datos.
- El script de provisión solo se ejecuta con un volumen vacío en la primera inicialización. En reinicios posteriores se reutilizan las bases y los roles existentes; no se duplican objetos ni se cambian contraseñas de forma automática.
- Cambiar una contraseña existente requiere el procedimiento explícito de rotación documentado en [configuracion.md](configuracion.md).
- Eliminar `postgres_data` es una acción destructiva explícita, separada del apagado normal y de la limpieza por fallo. Requiere `docker compose down --volumes` o la eliminación manual del volumen, y borra todos los datos y objetos de la base. Nunca debe usarse en la limpieza rutinaria.

Para los comandos manuales, la verificación de salud, el reinicio y la limpieza, consultar [operacion.md](operacion.md).
