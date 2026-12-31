# Configuración local

La configuración local se guarda en un archivo `.env` en la raíz del repositorio. El único archivo de entorno versionado es `.env.example`, que contiene valores no secretos y placeholders; el archivo `.env` real está ignorado por Git y nunca debe commitearse.

## Crear el archivo local

Copiar la plantilla y editarla localmente:

```powershell
Copy-Item .env.example .env
```

En shells POSIX:

```sh
cp .env.example .env
```

No modificar `.env.example` con contraseñas reales. El script de arranque lee el archivo sin expansión de shell y valida todos los valores antes de invocar Docker Compose.

## Variables de entorno requeridas

Todas las variables son obligatorias y deben estar presentes con un valor no vacío.

| Variable | Secreta | Valor en la plantilla | Propósito y regla |
|---|---:|---|---|
| `POSTGRES_USER` | No | `medical_admin` | Usuario administrador de PostgreSQL; solo para inicialización, provisión y mantenimiento. Debe ser distinto de todos los usuarios de servicio. |
| `POSTGRES_PASSWORD` | Sí | `change_me_postgres_admin_password` | Contraseña del administrador. Es un placeholder que debe reemplazarse localmente. |
| `POSTGRES_DB` | No | `postgres` | Base de mantenimiento. No es una base de aplicación y los roles de servicio no pueden conectarse a ella. |
| `AUTH_DB_USER` | No | `auth_service` | Rol propietario de `auth_db` para el futuro servicio de autenticación. |
| `AUTH_DB_PASSWORD` | Sí | `change_me_auth_db_password` | Contraseña de `AUTH_DB_USER`. Placeholder a reemplazar. |
| `USERS_DB_USER` | No | `users_service` | Rol propietario de `users_db` para el futuro servicio de usuarios. |
| `USERS_DB_PASSWORD` | Sí | `change_me_users_db_password` | Contraseña de `USERS_DB_USER`. Placeholder a reemplazar. |
| `DOCTORS_DB_USER` | No | `doctors_service` | Rol propietario de `doctors_db` para el futuro servicio de doctores. |
| `DOCTORS_DB_PASSWORD` | Sí | `change_me_doctors_db_password` | Contraseña de `DOCTORS_DB_USER`. Placeholder a reemplazar. |

Los nombres de las bases de aplicación no son variables de entorno. Se fijan por convención del proyecto como `auth_db`, `users_db` y `doctors_db` para evitar desviaciones accidentales del catálogo.

## Reglas de validación

El arranque rechaza la configuración antes de crear o iniciar cualquier recurso cuando se incumple alguna de estas reglas:

- Todas las variables de la tabla deben existir y tener un valor no vacío.
- Las cuatro contraseñas deben ser diferentes entre sí; no se permiten contraseñas duplicadas.
- Los cuatro usuarios deben ser diferentes entre sí; no se permiten usuarios duplicados.
- Las contraseñas secretas no pueden conservar un placeholder: cualquier valor que empiece por `change_me` se considera inválido.
- `POSTGRES_USER`, `POSTGRES_DB`, `AUTH_DB_USER`, `USERS_DB_USER` y `DOCTORS_DB_USER` deben cumplir `^[a-z_][a-z0-9_]*$` y tener como máximo 63 caracteres.
- Los mensajes de error identifican la variable y el motivo, pero nunca muestran el valor de una contraseña.
- El script no genera contraseñas ni sustituye valores faltantes por valores por defecto.

## Configuración del servicio de autenticación

El servicio de autenticación se ejecuta con las variables de entorno del proceso, pobladas desde el archivo `.env` de la raíz por el entorno de ejecución. Además de las variables de PostgreSQL de la tabla anterior, utiliza las siguientes variables.

### Base de datos del servicio de autenticación

El servicio reutiliza `AUTH_DB_USER` y `AUTH_DB_PASSWORD` de la tabla de variables de entorno requeridas: son las credenciales del rol propietario de la base fija `auth_db` y nunca debe usarse `POSTGRES_USER` para la aplicación. `AUTH_DB_USER` debe ser un valor no vacío; `AUTH_DB_PASSWORD` es secreta, no vacía y no puede conservar un placeholder que empiece por `change_me`.

| Variable | Obligatoria | Secreta | Valor por defecto o regla | Propósito |
|---|---:|---:|---|---|
| `AUTH_DB_USER` | Sí | No | Usuario de servicio no vacío; reutilizado de la tabla anterior | Rol propietario de `auth_db` para el servicio de autenticación. |
| `AUTH_DB_PASSWORD` | Sí | Sí | Contraseña no vacía sin placeholder `change_me`; reutilizada de la tabla anterior | Contraseña de `AUTH_DB_USER`; nunca se registra ni se muestra. |
| `AUTH_DB_HOST` | No | No | `postgres` | Host de PostgreSQL; si se define debe ser no vacío. |
| `AUTH_DB_PORT` | No | No | `5432` | Puerto de PostgreSQL; entero entre 1 y 65535. |

La URL de conexión derivada es `postgresql+psycopg://{usuario}:{contraseña}@{host}:{puerto}/auth_db`, con las credenciales codificadas para URL. El nombre de la base `auth_db` es fijo y no se configura mediante variables de entorno.

### Firma de tokens JWT

| Variable | Obligatoria | Secreta | Valor por defecto o regla | Propósito |
|---|---:|---:|---|---|
| `AUTH_JWT_SECRET` | Sí | Sí | Al menos 32 caracteres; rechaza valores que empiecen por `change_me` | Clave compartida con la que `JwtTokenService` firma y verifica los tokens JWT de acceso. |

`AUTH_JWT_SECRET` debe permanecer fuera del repositorio y nunca debe imprimirse en logs, respuestas o errores. El algoritmo de firma `HS256`, la duración de los tokens de acceso de `60 minutos` (`expiresIn=3600`), el rol inicial `patient` y el nombre de base `auth_db` son valores fijos del proyecto y no se configuran mediante variables de entorno.

### Bootstrap del administrador inicial

Las variables de bootstrap se usan únicamente cuando se ejecuta explícitamente la CLI de aprovisionamiento; el servicio HTTP no las necesita para arrancar. Ambas son obligatorias para esa CLI:

| Variable | Obligatoria | Secreta | Validación | Propósito |
|---|---:|---:|---|---|
| `AUTH_BOOTSTRAP_ADMIN_EMAIL` | Solo para la CLI | No | Email válido; se normaliza eliminando espacios y pasando a minúsculas, igual que en el registro público | Email de la cuenta administradora inicial. |
| `AUTH_BOOTSTRAP_ADMIN_PASSWORD` | Solo para la CLI | Sí | Al menos 8 caracteres, con al menos una letra y un número; rechaza placeholders que empiecen por `change_me`; mismas reglas que el registro público | Contraseña inicial de la cuenta administradora; nunca se muestra ni se registra. |

Procedimiento desde la raíz del repositorio (con el entorno de PostgreSQL y las variables de bootstrap ya definidas en `.env` o en el entorno del proceso):

```text
cd services/auth
python -m app.entrypoints.cli.bootstrap_admin
```

La CLI valida la configuración antes de abrir una sesión de base de datos. Si el email no existe, crea una cuenta con rol `admin` y contraseña almacenada como hash Argon2id. Si ya existe una cuenta con ese email y rol `admin`, termina con éxito sin duplicarla ni modificar su contraseña (operación idempotente). Códigos de salida: `0` cuando crea la cuenta o cuando el administrador ya existe; `2` ante errores de configuración o validación; `3` cuando el email pertenece a una cuenta no administradora; `1` ante errores inesperados o de base de datos. La CLI no imprime contraseñas, hashes ni secretos.

## Provisión en la primera inicialización

El script `infra/postgres/init/create-service-databases.sh` se ejecuta dentro del contenedor PostgreSQL únicamente cuando el volumen de datos está vacío. En esa primera inicialización:

1. Crea un rol de inicio de sesión para cada servicio con `LOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION` y `NOBYPASSRLS`.
2. Crea `auth_db`, `users_db` y `doctors_db`, cada una propiedad de su rol correspondiente.
3. Revoca `CONNECT` de `PUBLIC` y de los otros roles de servicio en cada base.
4. Concede `CONNECT` únicamente al rol propietario de cada base.
5. Revoca `CONNECT` de `PUBLIC` y de los roles de servicio en la base de mantenimiento `postgres`.

Los nombres de base son fijos y los valores de usuario y contraseña provienen exclusivamente del archivo `.env`.

En arranques posteriores con el mismo volumen `postgres_data`, el script de inicialización no vuelve a ejecutarse: las bases y los roles existentes se reutilizan, no se duplican y no se modifican las contraseñas de forma automática. Cambiar una contraseña en `.env` no cambia por sí solo la contraseña almacenada en PostgreSQL; para ello debe realizarse la rotación explícita descrita a continuación.

## Rotación explícita de contraseñas

La rotación es una operación administrativa deliberada. Afecta a una contraseña existente en PostgreSQL y debe mantenerse sincronizada con el archivo `.env`. No se ejecuta automáticamente durante el arranque ni al reiniciar el contenedor.

1. Generar una contraseña nueva y actualizar en `.env` la variable correspondiente: `POSTGRES_PASSWORD` para el administrador, o `AUTH_DB_PASSWORD`, `USERS_DB_PASSWORD` o `DOCTORS_DB_PASSWORD` para un servicio. No escribir la contraseña en el repositorio ni en el historial de comandos.
2. Abrir una sesión administrativa de `psql` dentro del contenedor. Desde la raíz del repositorio:

   ```text
   docker compose --project-directory . --env-file .env exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
   ```

3. Dentro de `psql`, cambiar la contraseña de forma interactiva con `\password`, indicando el nombre del rol. Por ejemplo, para el administrador o para un servicio:

   ```text
   \password medical_admin
   \password auth_service
   \password users_service
   \password doctors_service
   ```

   `psql` solicita la contraseña nueva dos veces y no la muestra en pantalla. Si se usa `ALTER ROLE ... WITH PASSWORD`, hacerlo también dentro de la sesión interactiva de `psql` y nunca pasar la contraseña como argumento de shell ni dejarla en el historial. El nombre del rol debe corresponder al valor actual de la variable en `.env` (`POSTGRES_USER`, `AUTH_DB_USER`, `USERS_DB_USER` o `DOCTORS_DB_USER`).

4. Comprobar que el valor de `.env` coincide con la contraseña nueva. Las conexiones nuevas deben usar la contraseña nueva; las sesiones ya abiertas pueden permanecer activas hasta que se reconecten. En fases posteriores, reiniciar o reconectar el servicio afectado para que use la credencial actualizada. En esta fase no existen servicios de aplicación en ejecución.

5. Repetir el procedimiento solo para las contraseñas que se deseen rotar. El administrador conserva el acceso de mantenimiento; las contraseñas de servicio siguen siendo independientes entre sí.

La contraseña administrativa y las contraseñas de los servicios no deben compartirse ni reutilizarse. Los servicios futuros solo reciben la contraseña de su propia base.

## Volumen persistente y eliminación destructiva

Los datos de PostgreSQL se almacenan en el volumen nombrado `postgres_data`. El apagado normal y la limpieza tras un fallo usan `docker compose down` sin la opción `--volumes`, por lo que el volumen y los datos se conservan.

La eliminación del volumen es una acción **destructiva** y explícita, separada del apagado normal. El comando siguiente borra el volumen `postgres_data`, todas las bases, los roles y los datos almacenados:

```text
docker compose --project-directory . --env-file .env down --volumes
```

Advertencia: **no usar `--volumes` en la limpieza rutinaria ni como parte del reinicio normal**. Solo debe ejecutarse cuando se solicite explícitamente reiniciar el catálogo desde cero y se acepte la pérdida de todos los datos. Después de una eliminación destructiva, el siguiente arranque vuelve a ejecutar la inicialización y crea bases y roles nuevos; no intenta recuperar datos anteriores.

Para los procedimientos manuales de arranque, salud, apagado, reinicio y diagnóstico, consultar [operacion.md](operacion.md). Para el modelo de aislamiento y alcance, consultar [arquitectura.md](arquitectura.md).
