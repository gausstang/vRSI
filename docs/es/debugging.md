# Depuración de vRSI

[English](../debugging.md) · [简体中文](../zh-CN/debugging.md) · [日本語](../ja/debugging.md) · [한국어](../ko/debugging.md) · **Español** · [Deutsch](../de/debugging.md) · [Français](../fr/debugging.md)

## 1. Primeros pasos

```bash
vrsi --version
vrsi doctor                  # Python, OS/CPU, sqlite3, cryptography (ok / missing / BROKEN), Argon2id, pyarrow
vrsi info STORE              # store id, format, segments, head seq, encryption, runs
vrsi verify STORE            # exit 0 = valid, 1 = problems found (listed), 3 = could not run
vrsi verify STORE --json     # machine-readable report
```

Códigos de salida de todos los comandos: `0` correcto, `1` comprobación fallida (verify, validate, evidence por debajo
del umbral cuando corresponde), `2` error de uso, `3` error de ejecución (almacén inexistente, clave incorrecta, problema
de permisos, ...), `141` el lector de una tubería la cerró antes de que terminara la salida (`vrsi cat STORE | head`),
lo cual no es un error.

Obtenga una traza completa de Python en lugar de un mensaje `error:` de una línea:

```bash
VRSI_DEBUG=1 vrsi verify STORE          # Windows PowerShell: $env:VRSI_DEBUG=1; vrsi verify STORE
```

### El registro

Un comando imprime su resultado en la salida estándar y sus errores (`error: ...`) en la salida de error estándar.
Todo lo demás, lo que ocurre mientras se ejecuta, va al módulo estándar `logging`: un servidor que arrancó, un
inicio de sesión que sigue con el valor por defecto, un registro que no pudo escribirse, una tabla que el centro
rechazó, un enlace que se cortó. Los comandos `vrsi` y `vrsi-center` escriben ese registro en la salida de error
estándar, una línea por entrada:

```
2026-12-27T12:40:01Z WARNING vrsi.core.recorder: failed to record eval (loop continues)
```

La hora es UTC; después vienen el nivel (`DEBUG`, `INFO`, `WARNING`, `ERROR`), el logger y el mensaje. Cada módulo
registra con su propio nombre (`vrsi.core.recorder`, `vrsi.dashboard.server`, `vrsi_center.server`, ...), así que
los loggers `vrsi` y `vrsi_center` los contienen todos. Dos variables lo cambian:

| variable | valores | por defecto |
|---|---|---|
| `VRSI_LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO`; `DEBUG` cuando `VRSI_DEBUG` está definida |
| `VRSI_LOG_FORMAT` | `text`, o `json`: un objeto por línea con `ts`, `level`, `logger`, `msg`, y `exc` con un traceback | `text` |

En `DEBUG` el panel y el centro registran cada petición (método, ruta, estado; nunca la dirección del cliente) y el
centro el traceback de cada conexión que cerró. El registro no contiene cargas útiles, prompts, claves ni
contraseñas.

Un programa que importa vRSI configura el logging por sí mismo, como con cualquier biblioteca; vRSI no añade
entonces ningún handler. Sin ninguna configuración, Python muestra igualmente `WARNING` y `ERROR` en la salida de
error estándar. Para ver más:

```python
import logging
logging.basicConfig(level=logging.INFO)
logging.getLogger("vrsi").setLevel(logging.DEBUG)
```

## 2. Problemas de registro dentro de su bucle

* `Recorder(strict=True)` (predeterminado) lanza una excepción ante entradas no válidas. Es lo que conviene durante la
  integración.
* `Recorder(strict=False)` anota el problema en el logger `vrsi` y deja que su bucle siga. Úselo en ejecuciones de
  producción.
* El envoltorio `@rec.evaluator` nunca lanza una excepción por culpa de vRSI, diga lo que diga `strict`; siempre devuelve
  sin cambios el resultado de su evaluador.
* `Recorder(background=True)` escribe desde un hilo. Los errores de validación aparecen en `flush()`/`close()`. Con
  `on_full="drop"`, el número de registros descartados está en `rec.dropped` y se informa al cerrar.
* Mire lo que se escribió: `vrsi cat STORE --type eval --since 0 | head` (descifra si proporciona la clave).
* Valide un archivo escrito a mano o convertido antes de importarlo: `vrsi validate records.jsonl`.

## 3. Mensajes de `vrsi verify` y qué hacer

| mensaje | significado | qué hacer |
|---|---|---|
| `torn tail (N bytes without newline)` | el proceso o la máquina murió en mitad de una escritura | inofensivo; el siguiente escritor lo trunca y anota los bytes eliminados en un campo `seg.torn` |
| `hash chain broken (prev mismatch)` | se editó, insertó, borró o reordenó una línea | trate el almacén como manipulado; restaure desde una copia de seguridad; compare con `vrsi cat` alrededor de ese seq |
| `seq N, expected M` | falta una línea o está duplicada | igual que arriba |
| `line is not in RFC 8785 canonical form` | una herramienta reescribió el archivo (formateador, editor, `jq`) | nunca edite los almacenes directamente; exporte, transforme y vuelva a importar |
| `checkpoint sidecar mismatch` / `checkpoint count` / `last-hash mismatch` | un segmento cerrado fue truncado o modificado | restaure ese segmento |
| `segment gap: 000004 follows 000002` | falta un archivo de segmento entero | restáurelo, o bien se usó mal `vrsi gdpr shred-segment` (la destrucción conserva el archivo) |
| `wrapped data key file was altered` | se sustituyó `keys/NNNNNN.dek` | restaure el archivo de clave; un segmento destruido aparece como destruido, no como alterado |
| `zero-trust: closed segment is not anchored` | el modo estricto espera anclajes, pero el segmento se escribió sin ellos | se escribió antes de activar el modo estricto; acéptelo o vuelva a exportar en modo estricto |
| `zero-trust: anchor MAC mismatch (history rewritten ...)` | la cadena es coherente internamente pero no coincide con su clave de anclaje externa | suponga que el almacén fue reescrito; compruebe también que usa la clave de anclaje correcta |
| mensajes de esquema (`eval: missing field ...`) | un registro infringe el esquema `vrsi/0.1` | localice al escritor; `vrsi verify --shallow` comprueba solo la cadena |

## 4. Errores de ejecución frecuentes

| error | causa | solución |
|---|---|---|
| `store is locked by another writer` | un solo escritor por almacén (bloqueo de archivo del SO) | detenga el otro proceso; los lectores (`cat`, `serve`, `verify`) nunca necesitan el bloqueo. Use un almacén por proceso o por directorio de ejecución |
| `not a vRSI store (missing vrsi.json)` | ruta incorrecta | apunte al directorio que contiene `vrsi.json` |
| `store is encrypted; unlock it ...` | no se dio ninguna clave | `VRSI_PASSPHRASE=...`, `--passphrase-file` o `--key-file` |
| `DecryptionError` / fallo de autenticación | frase de contraseña incorrecta o texto cifrado modificado | compruebe la frase de contraseña; si es correcta, los datos fueron modificados |
| `encryption unavailable` / `cryptography: BROKEN` | el extra no está instalado o los enlaces fallan en este Python | `pip install "vrsi[crypto]"`; en versiones preliminares de Python use una versión publicada |
| `existing store is not encrypted; encryption cannot be added later` | el cifrado se elige en `init` | cree un almacén cifrado nuevo y vuelva a registrar, o exporte y mantenga protegido el almacén en claro |
| `zero-trust: unsafe store permissions` | modo estricto y archivos accesibles para el grupo o para todos | `vrsi zerotrust harden STORE` (pone 0700/0600) |
| `zero-trust: the anchor key must live outside the store` | `VRSI_ANCHOR_KEY` apunta dentro del almacén | mueva la clave, por ejemplo a `~/.config/vrsi/anchor.key` |
| `PayloadDisabled` | el almacén de cargas útiles está desactivado por defecto | `vrsi payload enable STORE` solo si de verdad necesita el contenido en bruto; lea antes docs/gdpr.md |
| `--format parquet` falla | falta `pyarrow` o no hay wheel para este Python/CPU | `pip install "vrsi[parquet]"` en Python ≥ 3.10, o exporte CSV y convierta en otro sitio |

## 5. Modo de reutilización

Cada respuesta de reutilización es un `Advice` con `outcome` = `ok`, `denied`, `budget_exhausted`, `timeout` o `error`, y
`value=None` salvo que sea ok. Su bucle debe continuar con su propio valor predeterminado cuando `adv.ok` es falso; vRSI
nunca lo bloquea. El motivo de `denied` y la traza de `error` se anotan en el logger `vrsi`.

* `denied`: la función no está en `reuse=[...]`, el registrador está en modo de observación, una regla de fuga rechazó la
  consulta (por ejemplo, una consulta de holdout fuera de `holdout_gate`) o, en modo de confianza cero, el registro no
  superó la verificación.
* `budget_exhausted`: el `holdout_budget` declarado se ha agotado.
* `timeout`: la consulta tardó más que el tiempo límite de reutilización (2 s por defecto; `rec.reuse.timeout = 5.0` para
  cambiarlo).
* Cada consulta respondida se registra a su vez como un registro `read` con el seq de la instantánea y un hash de la
  respuesta, de modo que `vrsi cat STORE --type read` muestra exactamente lo que vio el bucle.

## 6. Panel

```bash
vrsi serve STORE                 # prints http://127.0.0.1:PORT/   log in there (a new dashboard: admin / admin)
vrsi serve STORE --port 8765
```

* `401 log in first`, o la página de inicio de sesión en lugar del panel: inicie sesión con su usuario y contraseña (un
  panel nuevo: `admin` / `admin`; cambie ambos en *Cuenta*). Reiniciar el servidor termina todas las sesiones.
* `421 Misdirected Request`: la cabecera `Host` no es `127.0.0.1`, `localhost` ni `[::1]`. Use una de ellas; a través de
  un túnel SSH use `http://127.0.0.1:LOCALPORT/`.
* La contraseña correcta se rechaza, y el servidor imprimió `dashboard locked after N failed authentication attempts`
  (modo de confianza cero, 10 fallos): reinicie el servidor. Sin confianza cero, cinco contraseñas erróneas seguidas
  bloquean ese nombre de usuario durante un minuto.
* De vuelta en la página de inicio de sesión tras una sesión larga: una sesión dura 8 horas; inicie sesión de nuevo.
  Contraseña olvidada: detenga el servidor, borre `<store>/keys/dashboard-users.json` y arranque de nuevo; el acceso
  vuelve a ser `admin` / `admin`.
* El modo de confianza cero falla de forma cerrada: si la verificación falla, el panel muestra el error en lugar de los
  datos.
* No se carga nada y la consola del navegador menciona CSP: algo intentó cargar un recurso externo; las páginas de vRSI no
  lo hacen, así que revise las extensiones del navegador.
* Enlazar a `0.0.0.0` o a una dirección de la LAN se rechaza por diseño. Use un túnel SSH para verlo a distancia.

### El interruptor de depuración inseguro

Para sesiones de depuración cortas en las que el inicio de sesión estorba (por ejemplo, al usar `curl` en scripts contra
los puntos de acceso JSON):

```bash
vrsi serve STORE --insecure-debug-no-auth
```

Esto desactiva el inicio de sesión y la comprobación de Host, e imprime una advertencia grande en stderr al arrancar:

```
################################################################################
#  WARNING: vRSI dashboard started with --insecure-debug-no-auth               #
#  Login and Host checks are OFF. Any local process or any web page open in a  #
#  browser on this machine (via DNS rebinding) can read this dashboard.        #
...
```

Sigue enlazándose solo a loopback y sigue siendo de solo lectura. Se rechaza si se combina con `--zero-trust`. No lo use
en máquinas compartidas.

## 7. Modo de confianza cero

```bash
vrsi zerotrust status [STORE]     # what is always on, what strict mode adds, anchor key location, permission problems
vrsi --zero-trust verify STORE    # verify with anchors and permissions enforced
VRSI_ZERO_TRUST=1 python train.py # strict mode for the Recorder via environment
```

Si el modo estricto es demasiado lento con registros muy largos, manténgalo activado para `verify` y para el panel, y
desactive `verify_reads` en el registrador pasando una política explícita (`Recorder(..., zero_trust=vrsi.security.zerotrust.Policy.strict(verify_reads=False))`), y documente esa decisión.

## 8. Informar de un error

Ejecute `vrsi doctor --json` y `vrsi verify STORE --json`, y adjunte ambos. **No adjunte el almacén, los archivos de claves
ni las cargas útiles**; pueden contener datos personales. Lo ideal es una reproducción mínima con datos de `vrsi demo`. Los
problemas de seguridad van al canal privado de [SECURITY.md](../../SECURITY.md), no a las incidencias públicas.

### Volcados de fallos (desactivados por defecto)

Un error de vRSI termina un comando con un traceback de Python en lugar de un mensaje `error:` de una línea. Para
conservarlo para un informe de error, active los volcados de fallos y vuelva a ejecutar el comando:

```bash
VRSI_CRASH_DUMP=1 vrsi verify STORE     # or: vrsi --crash-dump verify STORE
                                        # Windows PowerShell: $env:VRSI_CRASH_DUMP=1; vrsi verify STORE
vrsi crash-report list                  # newest first
vrsi crash-report show                  # the newest, exactly as it is on disk; or give a name from the list
vrsi crash-report delete NAME           # or --all
```

- **Solo local.** El volcado es un archivo JSON en `VRSI_CRASH_DIR`, si no en `~/.local/state/vrsi/crash/`
  (`%LOCALAPPDATA%\vrsi\crash\` en Windows, una carpeta propia del usuario), con permisos solo para el propietario
  en Linux y macOS. No se envía nada; usted decide qué adjuntar a una incidencia. Se conservan los 20 volcados más
  recientes y los anteriores se borran.
- **Qué contiene:** las versiones de vRSI, del formato de datos y de Python, el sistema operativo y el procesador, las
  palabras y opciones del comando, los nombres de las variables `VRSI_*` definidas (valores solo para `VRSI_LANG`,
  `VRSI_ZERO_TRUST`, `VRSI_DEBUG`, `VRSI_CRASH_DUMP`, `VRSI_LOG_LEVEL`, `VRSI_LOG_FORMAT`) y el error con sus causas y su traceback (archivo, línea,
  función; la línea de código solo para los archivos propios de vRSI y de Python).
- **Qué no contiene:** registros del log, payloads, prompts, claves, frases de paso ni contraseñas. El nombre del
  equipo, el nombre de usuario y cada ruta absoluta (inicio, directorio de trabajo, almacenes, archivos pasados al
  comando) se sustituyen por `<host>`, `<user>` y `<path>`; los directorios propios de vRSI y de Python por `<vrsi>` y
  `<python>`. Los mensajes de error se cortan a 500 caracteres.
- **Léalo antes de compartirlo.** Un mensaje de error que incluya texto de sus datos podría conservar parte de él;
  `vrsi crash-report show` muestra exactamente lo que se compartiría.
- Solo los errores que son fallos de vRSI escriben un volcado. Los errores de uso, los mensajes `error:` de una línea
  (almacén inexistente, clave incorrecta, ...) y Ctrl+C no. No se cubren los fallos del propio intérprete de Python
  (una violación de segmento) ni los errores dentro de su propio programa que usa vRSI como biblioteca.

## 9. Rastrear un número y encontrar dónde se registró una ejecución

Cada número del panel y del informe se calcula a partir de registros del log. Los números subrayados se pueden pulsar:
un panel enumera los registros que hay detrás del número, cada uno con su archivo y número de línea, el SHA-256 de esa
línea, si enlaza con la línea anterior, su origen (observado, inferido, importado), qué campos calculó el propio vRSI
y un recálculo del valor almacenado a partir de los resultados por ítem («40 / 60 = 0.667. Registrado: 0.667.
Coincide.»). Lo mismo desde la línea de comandos:

```bash
vrsi trace STORE 0193c1a2            # record id, unique id prefix (8+ characters) or seq number
vrsi trace STORE 412 --json          # the same as JSON
vrsi env STORE                       # host, user, directories, command line, runtime of every session
vrsi env STORE --no-host             # runtime facts only
vrsi env STORE --erase               # delete the local context files
```

```python
rec = vrsi.Recorder("store", run="exp-1", source="obs", context="host")   # the defaults
rec.eval(cand, dev, results, metric="acc", src="inf", inferred=["seed"])  # this record: seed was reconstructed
vrsi.Recorder("store", run="old-run", source="imp", context="off")        # importing finished logs
```

Lo que puede comprobar a mano: la línea *N* del archivo de segmento indicado es el registro, y el `sha256sum` de esa
línea (sin su salto de línea) es el hash mostrado.

**Origen.** `src` indica cómo se capturó un registro: `obs` tomado en vivo del bucle, `inf` reconstruido por un
adaptador, `imp` cargado desde registros después de la ejecución. `inferred` nombra campos concretos que se
reconstruyeron. La tarjeta «De dónde vienen los datos» cuenta los registros de una ejecución por origen y enumera lo
que la ejecución no registró (decisiones sin base, evaluaciones sin semilla, ninguna partición de reserva, ...). Un
valor no registrado se muestra como «–»; vRSI nunca lo rellena. vRSI registra lo que el bucle o su adaptador informan;
no puede comprobar que el propio bucle haya evaluado con honestidad.

**Entorno de ejecución.** Cada vez que un grabador abre el almacén escribe un registro `env` (sistema operativo,
arquitectura de CPU, versiones de Python, vRSI y paquetes de ML, número de CPU, identificador de proceso, commit de
git, nombre del host como seudónimo) y, en el nivel por defecto `host`, un archivo local `STORE/context/<hex>.json`
con el nombre del host, el nombre de usuario, el directorio de trabajo, la ruta del almacén, la ruta del script, la
ruta del intérprete, la línea de comandos y algunas variables de entorno (`CUDA_VISIBLE_DEVICES`, `OMP_NUM_THREADS`,
`SLURM_JOB_ID`, ...). Los valores de las opciones cuyo nombre contiene key, token, secret, pass, auth o cred, y los
argumentos que parecen credenciales, se sustituyen por `***`; es un mejor esfuerzo, así que no pase secretos por la
línea de comandos. Elija el nivel con `Recorder(context=...)` o `VRSI_CONTEXT`: `host` (por defecto), `basic` (solo el
registro `env`, sin seudónimo del host ni archivo), `off`. Los archivos locales los muestran `vrsi env` y el panel en
vivo, y se omiten de las exportaciones y de los informes salvo que indique `vrsi report --include-host`. Los almacenes
cifrados no reciben archivo de contexto.

## 10. Diagrama de proceso del bucle

La vista de una ejecución, en el panel y en el informe, empieza con un diagrama de proceso: una caja por etapa del
bucle, con los recuentos leídos de los registros de esa etapa, y flechas para los datos que pasaron entre etapas. Se
dibuja solo con los registros de la ejecución.

| etapa | registros |
|---|---|
| `propose` | `model_call`, `role` = `proposer` |
| `candidate` | `artifact` |
| `evaluate` | `eval`; `model_call`, `role` = `evaluator` / `judge` |
| `compare` | `stats` |
| `decide` | `decision` |
| `accepted` | `decision`, `verdict` = `accept` |
| `reuse` | `read` |
| `model_other` | `model_call`, `role` = `other` / — |

* El diagrama **sigue al bucle**. Candidatos, evaluar, comparar, decidir y aceptados se dibujan siempre, porque todos
  los tipos de bucle comparten esos registros. Proponer, consultas de reutilización y otras llamadas al modelo reciben
  una caja solo cuando la ejecución tiene esos registros o declara la etapa (una ejecución en modo `reuse` declara las
  consultas de reutilización); si no, se nombran en una línea bajo el diagrama. Un tipo de registro sin etapa propia
  (hoy `latent`) recibe una caja con el nombre del tipo en cuanto la ejecución tiene un registro así, de modo que los
  tipos nuevos aparecen sin cambiar el panel. La disposición se calcula a partir de las cajas y flechas presentes.
* Cuando la ejecución lleva una **declaración de adaptador** (un registro `adapter`, escrito por `vrsi.sdk.Adapter` o
  `Recorder.declare_adapter`), una caja vacía indica cuál de dos cosas ocurre: el adaptador comunica ese tipo de
  registro y no comunicó nada ("no registrado"; un tipo declarado recibe su caja antes de su primer registro), o el
  tipo queda fuera de lo que comunica el adaptador (caja punteada, "fuera del alcance del adaptador": el bucle puede
  tener la etapa, vRSI no puede verla). La línea bajo el diagrama nombra el adaptador y los tipos que declaró. Sin
  declaración no se sabe ninguna de las dos cosas y la caja solo dice "no registrado".
* Una **caja discontinua** no tiene registros. vRSI no puede saber si el bucle omitió esa etapa o la ejecutó sin
  comunicarla, y el diagrama no afirma ninguna de las dos cosas.
* Los números de una **flecha** son enlaces registrados sobre el total, por ejemplo `20 / 21`: 20 de 21 artefactos
  tienen al menos una evaluación. La diferencia es lo que el registro no conecta. Una flecha discontinua no tiene
  ningún enlace.
* La **caja resaltada** escribió el registro más reciente de la ejecución. En un bucle que ha dejado de avanzar, es
  la última etapa que comunicó algo.
* **Pulse una caja** para abrir sus registros más recientes con archivo, número de línea y hash (sección 9).
* Los tipos de registro que no describen ninguna etapa (`run`, `item_index`, `env`, ...) se cuentan bajo el diagrama,
  de modo que las cajas más esa línea suman todos los registros de la ejecución.
* En el panel en vivo el diagrama se vuelve a leer (`GET /api/v1/flow?run=...`) cuando el servidor avisa de registros nuevos (`GET /api/v1/events`, un flujo que lleva el tamaño del registro y nada de su contenido). Las tablas de
  debajo no; cuando van por detrás, la página lo indica y ofrece actualizar. El diagrama es de solo lectura.

## 11. Máquina de estados de la ejecución

Encima del diagrama de proceso, la vista de una sola ejecución muestra la ejecución como una máquina de estados
(`vrsi.dashboard.machine`). Se lee del registro de la ejecución, en el orden del registro, y de nada más.

* Un **estado** es una etapa. En una ejecución configurada desde una plantilla, los estados son las etapas de esa
  versión exacta de la plantilla, en las posiciones de la plantilla y con las cifras de la plantilla. Un registro
  está en cada etapa cuyo tipo de registro y `where` cumple; el que cumple varias (una `decision` de aceptación en
  las plantillas integradas) pasa por ellas en el orden de la plantilla. Un tipo de registro que ninguna etapa de la
  plantilla contiene recibe una caja propia, marcada *fuera de la plantilla*. En una ejecución sin plantilla, o
  cuando esta máquina no tiene la versión registrada, los estados son las etapas de la sección 10 que tienen
  registros, en el orden en que aparecieron por primera vez.
* Una **flecha** de A a B lleva un recuento: cuántas veces un registro en B llegó justo después de un registro en A
  en el registro de esta ejecución. Dice qué hay junto a qué en el registro. No dice que A causara B: dos escritores
  que registran a la vez (un entrenador y un evaluador) aparecen como idas y vueltas entre sus etapas.
* Un registro en el estado en el que la ejecución ya está es una **permanencia**, no un paso. Una caja muestra
  cuántas veces entró en ella la ejecución; su información emergente da también el número de permanencias. Si la
  plantilla dibuja una flecha de una etapa a sí misma, las permanencias se cuentan en esa flecha.
* Con una plantilla, cada flecha dice si **la plantilla la dibuja**. Una flecha de la plantilla que el registro nunca
  mostró va en línea discontinua y lleva `0`. Un paso que ocurrió y que la plantilla no dibuja se traza con línea de
  raya y punto y las palabras *fuera de la plantilla*. Ambos son hechos sobre el registro y la plantilla. vRSI no
  llama correcto ni incorrecto a ninguno de los dos.
* La **caja resaltada** (*actual*) es el estado del último registro. En el panel en vivo se mueve cuando llegan
  registros nuevos.
* **Haga clic en una caja o en una flecha** para ver sus últimos registros con archivo, número de línea y hash
  (sección 9). En una flecha son los registros que llegaron a B.
* **Mirar atrás.** El deslizador y los dos botones de paso muestran la máquina de estados tal como estaba tras los
  primeros *n* registros de la ejecución (`GET /api/v1/flow?run=...&upto=n`); *Seguir el registro* vuelve a la vista
  en vivo. Los pasos son registros, no rondas: el formato de datos no tiene ningún campo que diga a qué ronda del
  bucle pertenece un registro (un `artifact` puede llevar `gen` y una `decision` puede llevar `family`, los demás
  registros no llevan ninguno), así que vRSI no corta el registro en rondas. El informe sin conexión guarda un
  instante y no tiene deslizador. El diagrama de proceso de la sección 10 muestra siempre la ejecución entera.
* Los registros que describen la propia ejecución (`run`, `env`, `template`, ...) no están en ningún estado, salvo
  que una etapa de la plantilla los contenga.
* **Colores.** Se mantienen separadas dos clases de marcas. Los *hechos registrados* se colorean como lo que son: los
  veredictos de las decisiones de un estado, los registros cuyo `outcome` no es `ok` (`error` en rojo, los demás en
  ámbar), los pasos y tipos de registro que la plantilla no tiene (ámbar), una verificación fallida del registro
  (rojo, bajo el diagrama) y el tiempo desde el último registro (texto simple; no se le aplica ningún umbral). Las
  *reglas del autor de la plantilla* se listan bajo el diagrama con el número que leyó cada una; una regla que se
  cumple pone una barra y una bandera del color de su nivel en su etapa, o colorea su flecha. vRSI no tiene ninguna
  regla propia y una regla nunca actúa sobre el bucle ([templates.md](templates.md), sección 4.1).

## 12. El mismo ítem a lo largo de las evaluaciones

Un bucle que se mejora a sí mismo se lee ítem por ítem: la misma pregunta, respondida mal al principio y bien después,
o al revés. Un registro `eval` contiene un resultado por ítem, así que el recorrido de cada ítem está en el registro.
La tarjeta «El mismo ítem a lo largo de las evaluaciones» y el comando `vrsi items` alinean esos resultados.

```
vrsi items STORE --metric acc                      # split dev, the latest 40 evaluations, 200 items
vrsi items STORE --metric acc --lineage sha256:... # only this candidate and its ancestors
vrsi items STORE --metric acc --path wrong_right   # only the items that were wrong first and right last
vrsi items STORE --metric acc --item q017 --evals 0 --limit 0 --json
```

* Las **columnas** son los registros `eval` de la ejecución, la partición y la métrica elegidas, en el orden del
  registro. Cada una lleva su id de registro; en la página, el número de columna abre la línea del registro con
  archivo, número de línea y hash (sección 9), y la media recalculada a partir de los resultados por ítem almacenados.
* Las **filas** son ítems, emparejados por id de ítem a través de todos los índices de ítems que nombran esas
  evaluaciones, en orden de primera aparición. Una celda es lo que esa evaluación registró para el ítem: acierto o
  fallo en resultados binarios, el número de éxitos en recuentos, la puntuación en los demás casos; vacía cuando la
  evaluación no tiene resultado para el ítem (no está en su índice, o su `mask` lo deja fuera).
* Los **grupos** existen solo cuando todas las evaluaciones mostradas son binarias. Un grupo nombra el primer y el
  último resultado registrado de un ítem y si algún resultado intermedio difiere: `wrong_right`, `right_wrong`,
  `right_back`, `wrong_back`, `right`, `wrong`, `none`. Es una descripción de la fila, no un juicio, y abarca las
  evaluaciones mostradas, no otras anteriores que quedaron cortadas.
* **Entre dos evaluaciones vecinas**, el comando y la información emergente de la columna dan cuántos ítems tienen
  resultado en ambas y cuántos de ellos subieron o bajaron (como números; en una métrica donde menos es mejor, bajar
  es la mejora).
* **Intentos y pistas.** Un bucle puede registrar que una evaluación es un intento posterior sobre los mismos ítems,
  a qué intento sigue y qué se le mostró al sistema entre medias (`eval.attempt`, `after`, `feedback`;
  [data-format.md](data-format.md), sección 6.2, `Recorder.eval(..., attempt=2, after=first_id, feedback="hint",
  hints={item: text})`). Una columna así va marcada con ↻ y da, frente al intento al que sigue, cuántos ítems
  subieron o bajaron. Un ítem al que se mostró algo antes del intento tiene una barra sobre su celda (`*` en el
  comando), con el hash de lo que se le mostró; el texto en sí nunca se almacena. Así, «mal, se le mostró una pista,
  bien» se lee en una sola fila, y cada parte abre su línea del registro.
* Cuando el escritor no registra intentos, una columna solo se marca si evalúa **el mismo candidato que la columna
  anterior**; la vista no puede entonces distinguir «corregido tras una pista» de «evaluado otra vez». En el formato
  no hay número de ronda. La vista muestra lo que está registrado y nada más.
* **Evaluadores distintos.** Cada comparación de dos evaluaciones indica si sus campos `evaluator` difieren
  (`evaluator_differs`, con los dos valores). Si difieren, vRSI muestra un aviso: en la página, encima de la tabla de
  ítems, de la tabla del primer y el último artefacto y de la tabla de decisiones, con ⚠ en el número de columna o en
  el cambio; en `vrsi items`, en una línea bajo la columna; en `vrsi compare` y `vrsi evidence`, en la salida de error
  estándar, para que la salida estándar siga siendo un único documento JSON. El aviso es solo de visualización: las
  cifras, la decisión registrada, el registro `stats` y el nivel de evidencia son los mismos que sin él, y vRSI no
  rechaza la comparación. Si dos identificadores de evaluador corresponden al mismo evaluador lo juzga el lector; vRSI
  compara las cadenas.
* La página y el informe sin conexión contienen las últimas 40 evaluaciones y los primeros 200 ítems; el comando lo
  lee todo. Los ids de ítem aparecen tal como están en el registro (seudónimos por defecto). La vista no forma parte
  de las métricas que se envían a un nodo central ni de `vrsi metrics`.
