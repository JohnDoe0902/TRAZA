# Las 44 pruebas omitidas en este equipo

## Resultado actual

Medido el 08/12/2026 en la rama `feature/pulido-entrega-final-fabrizio`, sobre `main` en `acca49e` (con el PR #36 unido):

| Dónde | Aprobadas | Omitidas | Falla esperada | Fallidas |
|---|---:|---:|---:|---:|
| Este equipo (Windows, sin Docker) | 1033 | 44 | 1 (D-89) | 0 |
| CI de GitHub, `main` en `acca49e` | 1067 | 9 | 1 (D-89) | 0 |

Las dos corridas suman las mismas 1078 pruebas. La de este equipo incluye una prueba nueva de esta rama (la serie diaria por facultad); la CI es anterior a ella. Cobertura local de `backend`: 97 %. `ruff check` y `ruff format --check`: limpios.

## Por qué se omiten

| Grupo | Pruebas | Motivo local | Dónde sí se ejecutan |
|---|---:|---|---|
| `tests/unit/test_docker_files.py` | 35 | Este equipo no tiene Docker | En la CI de `main`: solo omite 9, así que estas 35 pasaron allí |
| `tests/integration/test_backup_restore.py` | 9 | Necesita el servicio `db` de docker compose | En ningún lado todavía con esta versión: la CI usa otro PostgreSQL. Johan las corre el 12/12 con Docker (`validacion_operativa.md`, paso 7) |

**Estas 9 no se declaran aprobadas.** La última corrida con Docker que consta es la de Johan en `copias_y_monitoreo.md`, cuando eran 6. Desde entonces se agregaron 3, sobre la copia de las fotos (`test_las_fotos_se_copian_con_la_fecha_de_la_base_y_el_mismo_limite`, `test_con_la_imagen_del_servidor_las_fotos_van_junto_a_la_base` y `test_si_las_fotos_no_se_pueden_copiar_no_queda_ninguna_copia`).

La falla esperada es `test_d89_propuesta_todo_respaldo_pide_revision` en `test_security_fallback.py` (`strict=True`). Describe cómo se comportaría la regla si el equipo aprueba D-89 con la opción encendida por defecto; mientras no lo decida, falla a propósito (D-89, ver `docs/propuestas/d89_respaldo_con_revision.md`). No se quita ni se debilita.

## Comprobación complementaria sin Docker

No reemplaza a las 9 pruebas. Se hizo con el PostgreSQL local, en bases desechables que después se borraron:

| Comprobación | Resultado (08/12) |
|---|---|
| `alembic upgrade head`, `downgrade base`, `upgrade head` | Sin errores; una sola cabeza, `0007` |
| `alembic check` | Sin diferencias entre modelos y migraciones |
| `seed --demo` y una pasada del worker | 2 facultades, 47 tickets, 191 trabajos procesados |

No se verificó aquí: la copia y restauración con `docker/backup.sh`, los reintentos dentro de contenedores, la red entre servicios ni el arranque de `docker compose`.

### Resultados anteriores (históricos)

- 07/12, `feature/cierre-integrante-c-fabrizio` sobre `1759c4c`: 821 aprobadas, 39 omitidas, 1 falla esperada; cabeza `0004`.
- 08/12, `feature/seguridad-calidad-final-fabrizio` sobre `f51b31f`: 1032 aprobadas, 44 omitidas, 1 falla esperada; cabeza `0007`.

## Para ejecutarlas todas (en un equipo con Docker)

```bash
docker compose up -d db
alembic upgrade head && python -m backend.scripts.seed
pytest -rs
```

## Lista

### `tests/unit/test_docker_files.py` (35)

- `test_compose_tiene_todos_los_servicios`
- `test_la_app_usa_la_base_del_servicio_db` (4: migrate, web, worker, bot)
- `test_arrancan_despues_de_las_migraciones` (3: web, worker, bot)
- `test_migrate_aplica_migraciones_y_seed_una_vez`
- `test_la_web_revisa_su_salud`
- `test_el_bot_solo_con_el_perfil_telegram`
- `test_las_claves_llegan_solo_desde_el_env` (4: migrate, web, worker, bot)
- `test_en_el_servidor_solo_caddy_sale_a_internet`
- `test_en_el_servidor_la_app_corre_en_produccion` (4: migrate, web, worker, bot)
- `test_la_web_confia_en_los_encabezados_de_caddy`
- `test_caddy_toma_el_dominio_del_env_y_reenvia_a_la_web`
- `test_los_qr_de_las_aulas_llevan_el_dominio_del_servidor`
- `test_duckdns_usa_el_token_del_env_sin_escribirlo`
- `test_la_copia_diaria_guarda_las_ultimas_siete`
- `test_la_primera_copia_espera_a_las_migraciones`
- `test_la_copia_usa_el_script_del_repo`
- `test_las_copias_quedan_en_el_servidor_y_no_en_git_ni_en_la_imagen`
- `test_la_copia_lee_las_fotos_del_mismo_volumen_que_la_web`
- `test_el_aviso_de_la_copia_a_kuma_es_opcional`
- `test_uptime_kuma_queda_adentro_y_su_panel_sale_por_caddy`
- `test_kuma_llega_al_dominio_sin_salir_a_internet`
- `test_sin_simulacro_ningun_servicio_cambia_direcciones`
- `test_el_corte_de_telegram_solo_toca_al_worker_y_al_bot`
- `test_el_corte_de_gemini_solo_toca_al_worker`

### `tests/integration/test_backup_restore.py` (9)

- `test_cp29_la_copia_se_restaura_con_tickets_y_bitacora`
- `test_la_copia_deja_solo_las_ultimas_siete`
- `test_las_fotos_se_copian_con_la_fecha_de_la_base_y_el_mismo_limite`
- `test_la_copia_se_intenta_otra_vez_si_la_base_aun_no_responde`
- `test_la_copia_se_rinde_al_llegar_al_limite_de_intentos`
- `test_los_reintentos_deben_ser_numeros_mayores_que_cero` (2: `BACKUP_RETRIES`, `BACKUP_RETRY_SECONDS`)
- `test_con_la_imagen_del_servidor_las_fotos_van_junto_a_la_base`
- `test_si_las_fotos_no_se_pueden_copiar_no_queda_ninguna_copia`
