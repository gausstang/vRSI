# Guía del RGPD

[English](../gdpr.md) · [简体中文](../zh-CN/gdpr.md) · [日本語](../ja/gdpr.md) · [한국어](../ko/gdpr.md) · **Español** · [Deutsch](../de/gdpr.md) · [Français](../fr/gdpr.md)

> Esta página explica cómo está diseñado vRSI para facilitar el cumplimiento del RGPD. **No es asesoramiento jurídico**.
> Usted (la organización que ejecuta vRSI) es el responsable del tratamiento de los datos que registra; consulte a su
> delegado de protección de datos o a un abogado.

## 1. Funciones

vRSI es software que se ejecuta íntegramente en sus máquinas y nunca transmite datos. Por tanto, los autores de vRSI no
reciben datos personales y no son ni responsables ni encargados del tratamiento en su uso. El responsable es usted. Si
reenvía exportaciones a otros sistemas (un almacén de datos, un bucket en la nube), esa transferencia la construye y la
gobierna usted; vRSI, deliberadamente, no tiene ninguna función de reenvío.

## 2. Qué registra vRSI por defecto (minimización de datos, art. 5.1.c y art. 25)

| dato | se guarda como | ¿dato personal? |
|---|---|---|
| identificadores de elementos de evaluación | **seudónimos HMAC-SHA256** con una clave por almacén (`pd: "pseudo"`) | los datos seudonimizados siguen siendo datos personales (Directrices 01/2025 del CEPD) si los elementos se refieren a personas |
| artefactos (prompts, habilidades, configuraciones, adaptadores) | solo el hash SHA-256, nunca el contenido; `private=True` usa HMAC en su lugar | el hash por sí solo no es legible, pero un contenido de baja entropía se puede adivinar: use `private=True` para todo lo sensible |
| resultados por elemento | bits, recuentos o números | normalmente no, salvo que se puedan vincular a una persona a través de los identificadores de elementos |
| llamadas a modelos | proveedor, modelo, recuentos de tokens, latencia, coste | no se registran mensajes ni respuestas |
| entrenamiento (ajuste fino completo, LoRA, QLoRA) | ajustes del adaptador, hiperparámetros, número de ejemplos, valores registrados, nombre del modelo base (de una ruta local solo el último componente) | no se registran ejemplos de entrenamiento |
| llamadas a herramientas de un harness de agentes | nombres de herramienta, servidor y agente, resultado, duración, tamaños; entrada, resultado, id de sesión e id de llamada como **seudónimos HMAC-SHA256** (`pd: "pseudo"`) | no se registran argumentos, resultados, directorio de trabajo ni ruta de la transcripción; los nombres de herramienta que usted elija no deben contener datos personales |
| latentes (embeddings, estados ocultos) | por defecto solo escalares derivados; los vectores, solo a través del almacén de cargas útiles | **sí**: los embeddings pueden invertirse para recuperar texto |
| texto en bruto, entradas, salidas | **no se registra** salvo que active el almacén de cargas útiles | sí |

Nunca ponga datos personales en campos de texto libre como `labels`, los nombres de ejecución o los campos de extensión
`x`. Use identificadores.

## 3. Almacén de cargas útiles (desactivado por defecto)

Si debe conservar contenido en bruto (por ejemplo, para depurar una regresión), active explícitamente el almacén de cargas
útiles:

```bash
vrsi payload enable STORE
```

```python
ref = rec.payload(content_bytes, subject="customer-123")   # sealed with a per-subject key (AES-GCM with vrsi[crypto])
```

* Cada interesado (o cada carga útil, cuando no se indica interesado) recibe su propia clave. Si `vrsi[crypto]` está
  instalado cuando se activa el almacén de cargas útiles, estas se sellan con AES-256-GCM; sin él se guardan como archivos
  en claro y la supresión consiste solo en borrar el archivo, así que instale primero el extra.
* El registro solo contiene la referencia opaca, nunca el contenido.
* La supresión destruye la clave (**borrado criptográfico**), borra el archivo y anexa un registro `erase`, de modo que el
  registro muestra que ocurrió y cuándo, sin revelar qué se suprimió.

## 4. Derechos de los interesados

| derecho | cómo |
|---|---|
| acceso / portabilidad (art. 15 y 20) | `vrsi cat STORE --run R` o `vrsi export --format jsonl`; para encontrar los elementos de una persona, calcule el seudónimo con la clave del almacén (`vrsi.Store(path).pseudonymizer()(item_id)`) y filtre |
| supresión (art. 17) | `vrsi gdpr erase STORE --subject ID` (todas las cargas útiles de un interesado) o `--ref REF` (una carga útil) |
| supresión de segmentos enteros | solo en almacenes cifrados: `vrsi gdpr shred-segment STORE N --yes` destruye la clave del segmento; la cadena sigue verificándose |
| limitación / oposición | deje de registrar los elementos del interesado; el envoltorio del evaluador acepta cualquier subconjunto |

El registro de eventos es de solo anexado y, por diseño, no contiene contenido personal en bruto. Si un identificador de
elemento seudonimizado debe dejar de ser vinculable, rote o destruya `keys/pseudonym.key` después de exportar lo que aún
necesite; a partir de entonces los seudónimos son irreversibles para todos, incluido usted.

## 5. Limitación del plazo de conservación (art. 5.1.e)

Fije un plazo de conservación por ejecución y aplíquelo con regularidad (por ejemplo, desde cron):

```python
vrsi.Recorder("STORE", run="exp-1", retention_days=90)
```

```bash
vrsi gdpr retention STORE       # erases payloads older than their run's retention period
```

## 6. Registro de las actividades de tratamiento (art. 30)

```bash
vrsi gdpr record STORE          # Markdown, fill in controller and DPO
vrsi gdpr record STORE --json
```

Enumera las categorías de datos que el almacén contiene realmente, la seudonimización, el cifrado, la conservación, si el
almacén de cargas útiles está activado y «sin destinatarios, sin transferencias» (vRSI no transfiere nada por sí mismo).

## 7. Seguridad del tratamiento (art. 32)

Véase [security.md](security.md): diseño solo local, cifrado en reposo opcional, protección de la integridad, modo estricto
de confianza cero, permisos de archivo solo para el propietario.

## 8. Lista de comprobación para un despliegue

1. Decida la finalidad y la base jurídica de los datos de evaluación que registra.
2. Mantenga activada la seudonimización (`pseudonymize_items=True`, el valor predeterminado) y use `private=True` para los
   artefactos sensibles.
3. Deje desactivado el almacén de cargas útiles salvo que lo necesite; si lo activa, use interesados y plazos de
   conservación.
4. Active el cifrado (`--encrypt`) en los almacenes que contengan algo personal; guarde las frases de contraseña en un
   gestor de secretos o en el llavero del SO.
5. Genere y archive el registro del art. 30.
6. Restrinja las exportaciones: exportar almacenes cifrados requiere `--allow-plaintext`, y usted es responsable de
   adónde van.
7. Programe `vrsi gdpr retention`.

## 9. Entorno de ejecución y archivos de contexto locales

Para que los ingenieros puedan encontrar la máquina, el directorio y el comando de una ejecución, vRSI registra el
entorno de ejecución en dos lugares:

* El registro `env` del log contiene datos del entorno que no identifican a una persona (sistema operativo,
  arquitectura de CPU, versiones de software, número de CPU, identificador de proceso, commit de git) y el nombre del
  host **solo como seudónimo con clave**.
* Un archivo local `context/<hex>.json` en el directorio del almacén contiene en claro el nombre del host, el nombre
  de usuario, los directorios y la línea de comandos. Un nombre de host o de usuario puede identificar a una persona,
  por lo que este archivo es un dato personal. No forma parte del registro de solo anexado, nunca se exporta, se omite
  de los informes salvo que se indique `--include-host`, y solo lo muestran `vrsi env` y el panel local, tras iniciar
  sesión.
* `vrsi-center uplink` (apagado mientras usted no lo inicie) envía la tabla de métricas al nodo central que usted indica:
  recuentos y números por etapa, con los nombres de ejecuciones, plantillas, etapas y campos. Si uno de esos nombres
  identifica a una persona, es un dato personal y el nodo central es su destinatario; elija nombres sin datos
  personales. No se envía nada del contenido de un registro. Véase [Nodo central](center.md).

Supresión: `vrsi env STORE --erase` borra los archivos y anexa un registro `erase` por archivo; el log conserva solo
el seudónimo. Minimización: establezca `VRSI_CONTEXT=basic` (sin archivo ni seudónimo del host) u `off` (nada) cuando
no se necesiten los detalles del host. `vrsi gdpr record` enumera ambos en el registro de actividades de tratamiento.
