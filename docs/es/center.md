# Nodo central: varios procesos RSI en una página

[English](../center.md) · [简体中文](../zh-CN/center.md) · [日本語](../ja/center.md) · [한국어](../ko/center.md) · **Español** · [Deutsch](../de/center.md) · [Français](../fr/center.md)

Un panel muestra un almacén. Para vigilar varios procesos RSI a la vez, cada máquina conserva su panel (un **subnodo**) y envía sus números a un **nodo central**, un programa aparte con su propia página. El nodo central solo muestra números. Los registros, artefactos y logs nunca salen del subnodo.

## 1. Qué envía un subnodo

Una tabla, la misma que imprime `vrsi metrics` y que ambas páginas exportan como CSV (formato `vrsi-metrics/1`):

```
store,snapshot,run,template,stage,metric,field,value,of
01a25545-8bc1-751a-970b-ed3106b7af55,54,,,,verified,,1,
01a25545-8bc1-751a-970b-ed3106b7af55,54,exp-1,hf-lora,train_log,count,,120,
01a25545-8bc1-751a-970b-ed3106b7af55,54,exp-1,hf-lora,train_log,latest,loss,0.41,120
```

* `store` es el identificador aleatorio del almacén, `snapshot` cuántos registros se leyeron.
* La primera fila dice si el almacén pasa la verificación (`verified`: 1 o 0).
* Una ejecución configurada con una [plantilla](templates.md) tiene una fila `count` por etapa y una fila por cada indicador de la plantilla (`latest`, `mean`, `min`, `max`, `sum` de un campo numérico; `of` = cuántos registros tenían el campo). Cualquier otra ejecución tiene una fila `count` por tipo de registro.
* En el formato no existe nada más. El nodo central lee cada celda de forma estricta: un número donde corresponde un número, una métrica de la lista anterior, nombres de 128 caracteres como máximo y sin caracteres de control. Una línea de log, otra columna o un texto más largo se rechazan en bloque.

**Los nombres salen del subnodo**: los nombres de ejecuciones, plantillas, etapas y campos se envían tal como están escritos. No ponga datos personales en ellos.

```bash
vrsi metrics ./store --out metrics.csv           # the same table from the command line
```

## 2. Configuración

El nodo central y el emisor son un paquete propio, `vrsi-center`, con el comando `vrsi-center`. Instálelo en la máquina del nodo central y en cada subnodo que envíe. `vrsi` por sí mismo no tiene código que escuche más allá de su propia máquina ni que se conecte a otra; una máquina sin `vrsi-center` no puede enviar nada.

```bash
python -m pip install vrsi-center                # brings vrsi in the same version
```

Cada lado crea una clave y un certificado y entrega el certificado al otro lado. `vrsi-center cert` necesita el paquete opcional (`pip install "vrsi[crypto]"`); sin él, el comando imprime la línea `openssl` equivalente. También sirven los certificados de sus propias herramientas, siempre que la clave sea de curva elíptica (P-256 o Ed25519).

```bash
# on the machine or in the container of the centre
vrsi-center cert center --out /srv/vrsi-center          # center.key (stays here) and center.pem
mkdir /srv/vrsi-center/nodes

# on every sub-node
vrsi-center cert gpu-box-1 --out ~/.vrsi-link           # gpu-box-1.key (stays here) and gpu-box-1.pem

# exchange the .pem files (they are not secret):
#   gpu-box-1.pem  ->  centre:   /srv/vrsi-center/nodes/gpu-box-1.pem
#   center.pem     ->  sub-node: ~/.vrsi-link/center.pem
```

Inicie el nodo central. Por defecto escucha en todas las direcciones de su máquina (`--host` para elegir una), porque recibir de otras máquinas es su función. El nombre de archivo en `nodes/` es el nombre que muestra la página; añadir o quitar un subnodo requiere reiniciar.

```bash
vrsi-center serve /srv/vrsi-center --port 8766         # https://<address of the centre>:8766/
```

Inicie el envío en el subnodo. Es un proceso propio, apagado mientras no lo inicie, y solo envía a la dirección que usted indique.

```bash
vrsi-center uplink ./store --center centre.example:8766 \
    --cert ~/.vrsi-link/gpu-box-1.pem --key ~/.vrsi-link/gpu-box-1.key \
    --center-cert ~/.vrsi-link/center.pem        # every 30 s; --interval N, --once
vrsi serve ./store                               # the sub-node's own dashboard, as before
```

## 3. Inicio de sesión

Ambas páginas requieren iniciar sesión: el panel del subnodo (`vrsi serve`) y el nodo central.

* Un panel nuevo empieza con el usuario `admin` y la contraseña `admin`. **Cambie ambos** en *Cuenta*, al final de la página. Hasta entonces, la página y la salida de arranque muestran una advertencia; el acceso por defecto sigue funcionando.
* La contraseña no se almacena. El archivo contiene, por usuario, una sal aleatoria y el hash scrypt (N=2^15, r=8, p=1): `<store>/keys/dashboard-users.json` en un subnodo, `<directory>/center-users.json` en el nodo central, legibles solo por su propietario.
* Las contraseñas erróneas se cuentan por nombre de usuario y por dirección de origen: cinco en un minuto bloquean ese par durante un minuto, de modo que las contraseñas erróneas de un extraño no le bloquean a usted desde su propia dirección. Como máximo se comprueban dos contraseñas a la vez; otro inicio de sesión en ese instante recibe `429` y basta con repetirlo.
* Una sesión es una cookie (`HttpOnly`, `SameSite=Strict`, en el nodo central también `Secure`), válida 8 horas y eliminada al reiniciar el servidor. Cambiar el usuario o la contraseña termina todas las demás sesiones.
* Contraseña olvidada: detenga el servidor, borre el archivo de usuarios y arranque de nuevo. El acceso vuelve a ser `admin` / `admin`.

## 4. El enlace cifrado

* Solo TLS 1.3, de la biblioteca estándar de Python. Las versiones anteriores y el HTTP sin cifrar no reciben respuesta.
* Sin autoridad de certificación y sin nombres de host: cada lado acepta exactamente el archivo de certificado que recibió (fijación). El subnodo comprueba el certificado del nodo central y el nodo central el del subnodo.
* Los certificados con clave RSA se rechazan al arrancar.
* La página del nodo central usa el mismo certificado. El navegador no lo conoce y muestra una advertencia hasta que importe `center.pem` como de confianza o ponga el nodo central detrás de su propio proxy inverso.
* Al arrancar, el nodo central imprime la huella SHA-256 de su certificado. Antes de aceptar la advertencia del navegador, compárela con la huella que muestra el navegador; de lo contrario, alguien entre usted y el nodo central podría leer su contraseña.
* Las claves privadas están sin cifrar en el disco, legibles solo por su propietario. En Windows el modo de archivo no tiene efecto: proteja la carpeta con sus permisos de acceso. Un certificado de `vrsi-center cert` es válido cinco años.
* Para retirar un subnodo, borre su archivo en `nodes/` y reinicie el nodo central.

## 5. No en el mismo contenedor

El nodo central no debe compartir contenedor con un subnodo. Dos comprobaciones imponen lo que un programa puede ver: `vrsi-center uplink` rechaza una dirección del nodo central que sea esta máquina (loopback), y el nodo central rechaza una tabla cuyo remitente tiene una dirección loopback o la propia dirección del nodo central, lo que ocurre exactamente cuando ambos se ejecutan en un mismo espacio de nombres de red. Dos contenedores en un mismo host tienen direcciones distintas y se aceptan. Esta comprobación compara direcciones y es de mejor esfuerzo: otro contenedor que usa la red del host se rechaza aunque sea un contenedor distinto, y un remitente cuya dirección se reescribe por el camino (NAT) puede pasar aunque esté en el mismo. Mantenerlos separados sigue dependiendo de cómo los despliegue.

## 6. Exportación

Ambas páginas tienen una única exportación: *Exportar métricas (CSV)*, la tabla anterior (el nodo central añade las columnas `node` y `received`). Ni las páginas ni el enlace pueden entregar registros o JSONL. `vrsi export` en la línea de comandos del propio subnodo no cambia; sirve para alimentar sus propios sistemas de datos y necesita acceso al almacén mismo. En un archivo exportado, a un nombre que empieza por `=`, `+`, `-`, `@` o un tabulador se le antepone un apóstrofo, para que un programa de hojas de cálculo no lo lea como fórmula. Lo que envía un subnodo no cambia.

## 7. Límites

* El nodo central conserva la última tabla de cada almacén (`<directory>/metrics/<node>/<store>.csv`), sin historial. Borrar la carpeta de un nodo elimina lo que el nodo central guarda de él.
* La página del nodo central vuelve a leer cada 5 segundos; un almacén sin noticias durante 2 minutos queda marcado.
* El nodo central solo puede observar. No tiene código que abra un almacén ni forma de enviar nada a un subnodo.
* Probado en una sola máquina, con las comprobaciones de mismo contenedor sustituidas en las pruebas; aún no se ha ejecutado entre contenedores o máquinas reales.
* El nodo central atiende como máximo 64 conexiones a la vez, conserva como máximo 64 almacenes por subnodo y acepta la tabla de un almacén como máximo cada 5 segundos (`429` en otro caso). Una tabla tiene como máximo 4 MiB y 50.000 filas.
