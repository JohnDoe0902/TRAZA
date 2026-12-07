# Las 39 pruebas omitidas

Medido el 07/12/2026 en la rama `feature/cierre-integrante-c-fabrizio`, con `main` en `1759c4c` integrado. Resultado local: **821 aprobadas, 39 omitidas, 1 falla esperada** (D-89), cobertura 97 %.

| Grupo | Pruebas | Motivo local | Dónde sí se ejecutan |
|---|---:|---|---|
| `test_docker_files.py` | 33 | Este equipo no tiene Docker ni WSL | CI de GitHub (`main`, `b2be34e`): 818 aprobadas y solo 6 omitidas, así que estas 33 pasaron allí |
| `test_backup_restore.py` | 6 | Falta el servicio `db` de docker compose | No en CI (usa otro PostgreSQL). Johan las corrió y pasaron con Docker Desktop (`copias_y_monitoreo.md`, 707 aprobadas) |

`docker/backup.sh` y los archivos de restauración no cambiaron desde esa corrida de Johan (`17af87b`).

## Comprobación complementaria sin Docker

No reemplaza a las 6 pruebas: usa el `sh` de Git y el PostgreSQL local, en dos bases desechables.

| Comprobación | Resultado |
|---|---|
| `alembic upgrade head`, `downgrade base`, `upgrade head` | Sin errores; una sola cabeza, `0004` |
| `alembic check` | Sin diferencias entre modelos y migraciones |
| `docker/backup.sh once` con 4 copias viejas y `BACKUP_KEEP=3` | Copia de 64 K y quedan las 3 más nuevas |
| `pg_restore` en otra base, con `seed --demo` | 7 usuarios, 40 tickets, 288 eventos, 92 avisos y 19 confirmaciones: iguales |

No se verificó aquí: los reintentos del script dentro de contenedores, la red entre servicios ni el arranque de `docker compose`.

## Para ejecutarlas todas (Johan, en un equipo con Docker)

```bash
docker compose up -d db
alembic upgrade head && python -m backend.scripts.seed
pytest -rs
```

## Lista

### `tests/unit/test_docker_files.py` (33)

- `test_compose_tiene_todos_los_servicios`
- `test_la_app_usa_la_base_del_servicio_db[migrate]`
- `test_la_app_usa_la_base_del_servicio_db[web]`
- `test_la_app_usa_la_base_del_servicio_db[worker]`
- `test_la_app_usa_la_base_del_servicio_db[bot]`
- `test_arrancan_despues_de_las_migraciones[web]`
- `test_arrancan_despues_de_las_migraciones[worker]`
- `test_arrancan_despues_de_las_migraciones[bot]`
- `test_migrate_aplica_migraciones_y_seed_una_vez`
- `test_la_web_revisa_su_salud`
- `test_el_bot_solo_con_el_perfil_telegram`
- `test_las_claves_llegan_solo_desde_el_env[migrate]`
- `test_las_claves_llegan_solo_desde_el_env[web]`
- `test_las_claves_llegan_solo_desde_el_env[worker]`
- `test_las_claves_llegan_solo_desde_el_env[bot]`
- `test_en_el_servidor_solo_caddy_sale_a_internet`
- `test_en_el_servidor_la_app_corre_en_produccion[migrate]`
- `test_en_el_servidor_la_app_corre_en_produccion[web]`
- `test_en_el_servidor_la_app_corre_en_produccion[worker]`
- `test_en_el_servidor_la_app_corre_en_produccion[bot]`
- `test_la_web_confia_en_los_encabezados_de_caddy`
- `test_caddy_toma_el_dominio_del_env_y_reenvia_a_la_web`
- `test_duckdns_usa_el_token_del_env_sin_escribirlo`
- `test_la_copia_diaria_guarda_las_ultimas_siete`
- `test_la_primera_copia_espera_a_las_migraciones`
- `test_la_copia_usa_el_script_del_repo`
- `test_las_copias_quedan_en_el_servidor_y_no_en_git_ni_en_la_imagen`
- `test_el_aviso_de_la_copia_a_kuma_es_opcional`
- `test_uptime_kuma_queda_adentro_y_su_panel_sale_por_caddy`
- `test_kuma_llega_al_dominio_sin_salir_a_internet`
- `test_sin_simulacro_ningun_servicio_cambia_direcciones`
- `test_el_corte_de_telegram_solo_toca_al_worker_y_al_bot`
- `test_el_corte_de_gemini_solo_toca_al_worker`

### `tests/integration/test_backup_restore.py` (6)

- `test_cp29_la_copia_se_restaura_con_tickets_y_bitacora`
- `test_la_copia_deja_solo_las_ultimas_siete`
- `test_la_copia_se_intenta_otra_vez_si_la_base_aun_no_responde`
- `test_la_copia_se_rinde_al_llegar_al_limite_de_intentos`
- `test_los_reintentos_deben_ser_numeros_mayores_que_cero[BACKUP_RETRIES]`
- `test_los_reintentos_deben_ser_numeros_mayores_que_cero[BACKUP_RETRY_SECONDS]`
