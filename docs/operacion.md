# Operación y arranque manual

Esta guía describe la operación de la base de infraestructura de la fase `000-project-configuration`. El camino manual y el script opcional producen el mismo resultado: iniciar y validar **solo** la red interna y el servicio `postgres` con PostgreSQL `healthy` en un máximo de **60 segundos**. No se inician servicios internos, gateway ni frontend.

Los comandos manuales se ejecutan desde la raíz del repositorio y usan el mismo proyecto Compose (`medical-center`), el mismo archivo de entorno (`.env`) y el mismo servicio (`postgres`) que el script.

## Verificación previa (preflight)

Antes de crear o iniciar recursos, comprobar:

1. **Docker disponible**: el ejecutable existe y el daemon responde.

   ```text
   docker --version
   docker version
   ```

2. **Docker Compose v2 disponible**:

   ```text
   docker compose version
   ```

   La versión principal debe ser 2 o superior. El script rechaza Compose v1.

3. **Configuración local válida**: existe `.env` en la raíz, contiene las nueve variables requeridas, no quedan placeholders `change_me_*`, las contraseñas y los usuarios son distintos entre sí y los identificadores cumplen `^[a-z_][a-z0-9_]*$` con máximo 63 caracteres. Las reglas completas están en [configuracion.md](configuracion.md).

Si falla la verificación de configuración o de requisitos previos, no se debe ejecutar ningún comando de Compose que cree o inicie recursos. El script devuelve el código `2` sin haber iniciado nada.

## Arranque manual de PostgreSQL

Desde la raíz del repositorio, iniciar únicamente el servicio `postgres` en segundo plano:

```text
docker compose --project-directory . --env-file .env up -d postgres
```

Notas:

- `--project-directory .` fija la raíz del proyecto; `--env-file .env` usa el mismo archivo local que el script.
- Se indica explícitamente el servicio `postgres`; no se inician otros servicios.
- No se publican puertos al host. PostgreSQL solo es accesible desde la red interna de Compose.
- No agregar opciones que publiquen puertos ni servicios adicionales.

## Verificación de salud y límite de 60 segundos

La salud se verifica consultando el estado del servicio `postgres` en Compose, que refleja el healthcheck `pg_isready` definido en `docker-compose.yml`. El comando equivalente al del script es:

```text
docker compose --project-directory . --env-file .env ps --all --format json postgres
```

La salida JSON debe mostrar el servicio `postgres` con estado `running` y salud `healthy`. En la salida tabular también se observa como `Up ... (healthy)`.

Reglas de espera y resultado:

- El límite máximo es de **60 segundos** desde el inicio del intento; el script usa un reloj monotónico y consulta cada segundo.
- El arranque solo se considera exitoso cuando PostgreSQL está `healthy` dentro de esos 60 segundos.
- Si el contenedor sale (`exited` o `dead`), queda `unhealthy` o no alcanza `healthy` en 60 segundos, el intento debe abortarse, ejecutar la limpieza sin borrar el volumen y devolver el código `3`.
- No se debe informar éxito mientras PostgreSQL no esté `healthy`.
- El script no reintenta automáticamente. Corregir la causa y volver a ejecutar.

Resultado esperado de un arranque exitoso:

- Red interna `medical-center-internal` creada.
- Único servicio en ejecución: `postgres`, con estado `healthy` dentro de 60 segundos.
- Las bases `auth_db`, `users_db` y `doctors_db` existen y son accesibles solo con sus credenciales dedicadas.
- El volumen `postgres_data` conserva los datos.
- Ningún puerto de PostgreSQL está publicado al host.
- No hay servicios de autenticación, usuarios, doctores, gateway ni frontend en ejecución.

## Arranque mediante el script opcional

El script `scripts/start.py` realiza la validación de configuración, las comprobaciones de requisitos previos, el arranque de solo `postgres`, el sondeo de salud con límite de 60 segundos, la limpieza segura ante fallo y los códigos de salida documentados. No requiere dependencias externas de Python.

```text
python scripts/start.py
python scripts/start.py --env-file PATH
```

Sin `--env-file`, usa `.env` en la raíz del repositorio, resuelta desde la ubicación del script. El script imprime mensajes concisos de etapa sin mostrar valores secretos.

| Código de salida | Significado |
|---:|---|
| `0` | PostgreSQL alcanzó `healthy` dentro de 60 segundos; el arranque fue exitoso. |
| `2` | Falló la validación de configuración o de requisitos previos; no se inició ningún recurso. |
| `3` | Falló el arranque de Compose o la disponibilidad de PostgreSQL; se intentó la limpieza. |
| `1` | Fallo inesperado del lanzador; se intentó la limpieza si Compose ya se había intentado iniciar. |

El script no reintenta ningún fallo de forma automática y no elimina el volumen `postgres_data`.

## Apagado normal y reinicio sin eliminar datos

El apagado normal detiene y elimina los contenedores y la red del intento, pero conserva el volumen persistente:

```text
docker compose --project-directory . --env-file .env down
```

Esta orden **no** usa `--volumes`; por tanto, `postgres_data` y los datos existentes se preservan.

Para reiniciar el servicio manteniendo los datos, usar el arranque normal de solo `postgres`:

```text
docker compose --project-directory . --env-file .env up -d postgres
```

También se puede reiniciar el contenedor existente con `docker compose --project-directory . --env-file .env restart postgres`; el volumen no se elimina. En ambos casos, esperar a que `postgres` esté `healthy` dentro de **60 segundos** y verificar el estado con la consulta de salud indicada arriba.

El reinicio no vuelve a ejecutar la inicialización si el volumen ya contiene datos: reutiliza las bases y los roles existentes sin duplicarlos ni cambiar contraseñas automáticamente. El apagado normal nunca debe usar `--volumes`.

## Limpieza tras un fallo

Si el arranque de Compose o la verificación de salud falla, ejecutar la limpieza del intento sin eliminar datos:

```text
docker compose --project-directory . --env-file .env down
```

La limpieza por fallo:

- elimina los contenedores y la red creados durante el intento;
- conserva el volumen `postgres_data` y todos los datos persistidos;
- **no** debe usar `--volumes` ni `-v`;
- no debe reintentar el arranque automáticamente.

El script realiza esta limpieza automáticamente cuando corresponde y devuelve `3` o `1` según el fallo original. Si la propia limpieza falla, el script muestra una advertencia sin secretos y conserva el código de salida original; no enmascara la categoría del fallo.

Regla general: **los comandos de limpieza no deben usar `--volumes`**. La única excepción es un reinicio destructivo solicitado explícitamente por el operador, descrito más abajo.

## Diagnóstico de fallos

| Categoría | Código típico | Causas comunes | Acción |
|---|---:|---|---|
| Configuración | `2` | Falta `.env`, variable ausente o vacía, placeholder `change_me_*`, contraseñas o usuarios duplicados, identificador inválido. | Corregir `.env` según [configuracion.md](configuracion.md). El error nombra la variable sin mostrar secretos. No se inició nada. |
| Requisitos previos | `2` | Docker no instalado, daemon detenido o sin respuesta, Docker Compose ausente o versión distinta de v2. | Iniciar Docker, verificar `docker version` y `docker compose version`; volver a ejecutar. No se inició nada. |
| Disponibilidad (readiness) | `3` | El contenedor `postgres` sale antes de estar `healthy`, reporta `unhealthy`, falla la consulta de estado o se agotan los 60 segundos. | Revisar `docker compose --project-directory . --env-file .env ps --all postgres` y `docker compose --project-directory . --env-file .env logs postgres`; corregir la causa; limpiar con `down` sin `--volumes` y reintentar manualmente. |
| Fallo inesperado | `1` | Error no controlado del lanzador o del entorno. | Revisar el mensaje; si Compose fue iniciado, el script intenta `down` sin volúmenes; corregir y reintentar manualmente. |

Consejos de diagnóstico:

- No imprimir ni pegar contraseñas del archivo `.env` en salidas, logs o tickets.
- No usar `docker compose ... down --volumes` para resolver un fallo de disponibilidad; borraría los datos.
- Si el contenedor sale durante la inicialización, revisar los logs de `postgres` y la validez de los identificadores y secretos; no modificar el script de inicialización sin actualizar la especificación.

## Reinicio destructivo y eliminación del volumen

La eliminación de datos es una acción explícita, destructiva y separada del apagado normal y de la limpieza por fallo. El siguiente comando elimina el volumen `postgres_data`, todas las bases, todos los roles y todos los datos persistidos:

```text
docker compose --project-directory . --env-file .env down --volumes
```

**Advertencia destructiva:** usar `--volumes` solo cuando se solicite explícitamente reiniciar el catálogo desde cero y se acepte la pérdida total de datos. No debe usarse en la limpieza rutinaria, en el apagado normal ni para recuperar un fallo de disponibilidad. Después de eliminar el volumen, el siguiente `up -d postgres` ejecuta de nuevo la inicialización y crea bases y roles nuevos; no recupera datos anteriores.

## Equivalencia entre el script y el camino manual

| Operación | Script opcional | Camino manual equivalente |
|---|---|---|
| Validar configuración y requisitos | Valida `.env`, Docker, daemon y Compose v2 antes de mutar recursos. | Revisar `.env` y ejecutar `docker --version`, `docker version` y `docker compose version`. |
| Iniciar solo PostgreSQL | Ejecuta `docker compose --project-directory <RAÍZ> --env-file <ENV> up -d postgres`. | Ejecutar `docker compose --project-directory . --env-file .env up -d postgres`. |
| Verificar salud (máximo 60 s) | Consulta `docker compose --project-directory <RAÍZ> --env-file <ENV> ps --all --format json postgres` cada segundo hasta `healthy` o hasta 60 s. | Ejecutar `docker compose --project-directory . --env-file .env ps --all --format json postgres` y repetir hasta `healthy` durante un máximo de 60 s. |
| Limpiar tras fallo | Ejecuta `docker compose --project-directory <RAÍZ> --env-file <ENV> down` sin `--volumes`. | Ejecutar `docker compose --project-directory . --env-file .env down` sin `--volumes`. |
| Apagar normalmente | No aplica; se documenta el camino manual. | Ejecutar `docker compose --project-directory . --env-file .env down` sin `--volumes`. |
| Reiniciar conservando datos | No aplica; un nuevo arranque reutiliza el volumen. | Ejecutar `docker compose --project-directory . --env-file .env up -d postgres` o `restart postgres`, esperar `healthy` ≤ 60 s. |

El proyecto Compose, el archivo de entorno, el servicio `postgres`, la red interna y la ausencia de puertos publicados son los mismos en ambos caminos. El script nunca inicia servicios internos, gateway ni frontend.
