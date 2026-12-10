# Modelo de seguridad y confianza cero

[English](../security.md) · [简体中文](../zh-CN/security.md) · [日本語](../ja/security.md) · [한국어](../ko/security.md) · **Español** · [Deutsch](../de/security.md) · [Français](../fr/security.md)

[Informar de una vulnerabilidad](../../SECURITY.md) · [RGPD](gdpr.md) · [Formato de datos](data-format.md)

vRSI es una biblioteca local. **No tiene ningún código de cliente de red**: ni telemetría, ni comprobación de
actualizaciones, ni registro remoto, ni «llamadas a casa». El único socket que abre es el del panel opcional, y solo en
loopback.

## 1. Dos capas

| | línea base | modo estricto de confianza cero |
|---|---|---|
| valor predeterminado | **siempre activada**, no se puede desactivar | **desactivado**, para no ralentizar la depuración diaria |
| cómo activarlo | | `Recorder(..., zero_trust=True)`, `vrsi --zero-trust <cmd>` o `VRSI_ZERO_TRUST=1` |
| red | el panel del almacén se enlaza solo a `127.0.0.1` / `::1`. Dos partes usan la red, ambas apagadas hasta que usted las inicia y ambas solo con TLS 1.3: `vrsi-center uplink` envía la tabla de métricas al nodo central que usted indica, `vrsi-center serve` recibe tablas y sirve su página ([Nodo central](center.md)) | igual |
| telemetría | ninguna | ninguna |
| efecto sobre el bucle RSI | modo de observación (solo lectura) por defecto; el modo de reutilización se activa función por función | igual |
| acceso al panel | inicio de sesión con usuario y contraseña (en disco solo el hash scrypt; acceso inicial `admin` / `admin`, con una advertencia hasta que se cambie) → cookie de sesión HttpOnly `SameSite=Strict`, 8 h; `Host` debe ser un nombre de loopback (bloquea el DNS rebinding); rutas de datos solo GET/HEAD, POST solo para los formularios de inicio de sesión y solo desde la propia página; CSP estricta; sin recursos externos | + el panel se bloquea tras 10 inicios de sesión fallidos |
| integridad | cadena de hashes + puntos de control, comprobados por `vrsi verify` a petición | + el escritor verifica todo el almacén antes de anexar; las consultas de reutilización y el panel vuelven a verificar cada vez que cambia el registro y **fallan de forma cerrada** |
| validación | al escribir | + cada registro se vuelve a validar al leer |
| resistencia a la manipulación frente a un atacante que puede reescribir todo el almacén | no cubierta (una reescritura coherente de todos los segmentos supera `verify`) | los segmentos cerrados están **anclados**: un HMAC sobre el punto de control con una clave guardada **fuera** del almacén (`~/.config/vrsi/anchor.key` o `VRSI_ANCHOR_KEY`) |
| permisos | los archivos de secretos se crean con 0600 | todos los archivos 0600 / directorios 0700; se rechazan los almacenes con archivos accesibles para el grupo o para todos (POSIX) |
| cifrado | opcional (`init --encrypt`) | opcional; `--require-encryption` rechaza los almacenes en claro |

La política la proporciona siempre quien llama (código, opción de la CLI, variable de entorno). **Nunca se lee del
almacén**, porque el almacén es precisamente aquello en lo que no confiamos.

Compruebe qué está activo: `vrsi zerotrust status [STORE]`. Corrija los permisos: `vrsi zerotrust harden STORE`.

### Interruptor de depuración para el inicio de sesión del panel

El inicio de sesión y la comprobación de `Host` forman parte de la línea base. Para sesiones de depuración cortas se pueden
desactivar con una opción de nombre explícito:

```bash
vrsi serve STORE --insecure-debug-no-auth
```

Imprime una advertencia grande al arrancar, mantiene el enlace solo a loopback y el acceso de solo lectura, y se rechaza
si se combina con `--zero-trust`. No tiene equivalente en variables de entorno ni en archivos de configuración, así que no
puede quedarse activado por descuido.

## 2. Modelo de amenazas

Dentro del alcance:

* **Exposición accidental** de datos de experimentos: no se envía nada a menos que usted inicie `vrsi-center uplink`, y entonces
  solo la tabla de métricas (números y los nombres de ejecuciones y etapas) al nodo central que usted indica; panel del
  almacén solo en loopback; minimización de datos (hashes y seudónimos HMAC en lugar de texto en bruto); cifrado en
  reposo opcional.
* **Otras páginas web locales** que leen el panel (CSRF, DNS rebinding): inicio de sesión + comprobación de `Host` +
  `SameSite=Strict` + CSP; la API de datos es solo GET, y los formularios de inicio de sesión solo se aceptan desde la
  propia página (comprobación de `Origin`).
* **Alguien en la red entre el subnodo y el nodo central**: TLS 1.3 con el certificado del otro lado fijado en ambos
  lados, sin RSA; el nodo central solo acepta una tabla que supera una comprobación estricta celda por celda y solo
  guarda números.
* **El acceso por defecto** `admin` / `admin` es de dominio público. Hasta que lo cambie, cualquiera que pueda llegar a
  la página puede iniciar sesión; la página y la salida de arranque lo dicen cada vez.
* **Ediciones silenciosas** del registro (por una herramienta, un script, una persona o un bucle con errores): la cadena
  de hashes, la comprobación de forma canónica, los números de secuencia sin huecos, los puntos de control y los archivos
  auxiliares detectan la inserción, el borrado, la reordenación, el truncamiento y la edición.
* **Reescritura completa** del almacén por alguien que puede escribir en el almacén pero no tiene la clave de anclaje: se
  detecta en modo estricto.
* **El bucle RSI que hace trampas con su propia evaluación**: los resultados de holdout solo están disponibles a través de
  una puerta de aprobado/suspenso con uso medido y presupuesto declarado; E4 exige que se respete el presupuesto; cada
  respuesta de reutilización queda registrada.
* **Cadena de suministro**: cero dependencias en tiempo de ejecución para el núcleo; los extras opcionales son muy
  conocidos (`cryptography`, `pyarrow`); sin scripts de instalación en el paquete npm; las publicaciones están previstas
  con PyPI Trusted Publishing y procedencia de npm.

Fuera del alcance (para esto necesita controles a nivel de SO):

* Un atacante con su cuenta de usuario o con root en la máquina (puede leer claves en memoria o en disco).
* Un atacante que tiene tanto el almacén como la clave de anclaje.
* Disponibilidad: cualquiera que pueda escribir en el directorio del almacén puede borrarlo. Haga copias de seguridad.
* Canales laterales, y la seguridad de su bucle RSI, de sus modelos y de sus evaluadores.

## 3. Cifrado en reposo (opcional)

Desactivado por defecto; `pip install "vrsi[crypto]"` y después `vrsi init STORE --encrypt` o `Recorder(..., encrypt=True)`.

* AEAD por línea: AES-256-GCM (predeterminado) o ChaCha20-Poly1305. No se usa RSA en ningún sitio.
* Nonce = número de segmento (4 bytes) ‖ número de secuencia (8 bytes): único por construcción, nunca aleatorio.
* AAD = el sobre exterior canónico, de modo que el texto cifrado no puede moverse a otra posición.
* Una clave de datos nueva por segmento, envuelta con una clave de cifrado de claves derivada con Argon2id (t=3, p=4,
  m=64 MiB) o, donde la compilación de OpenSSL no tiene Argon2id, con scrypt (N=2^17, r=8, p=1); o un archivo de clave en
  bruto de 32 bytes.
* La cadena de hashes se calcula sobre el texto cifrado, así que `vrsi verify` (y el verificador de npm) puede comprobar la
  integridad sin la clave.
* Destruir la clave envuelta de un segmento (`vrsi gdpr shred-segment`) deja ese segmento ilegible mientras la cadena sigue
  siendo verificable (borrado criptográfico).
* Una frase de contraseña perdida no se puede recuperar. Es intencionado.

Antes de distribuir compilaciones con cifrado en algunas jurisdicciones (por ejemplo, notificaciones de exportación o
requisitos de algoritmos nacionales en China), obtenga asesoramiento jurídico.

## 4. Secretos en disco

| archivo | contenido | quién lo crea |
|---|---|---|
| `STORE/keys/pseudonym.key` | clave HMAC para los seudónimos de identificadores de elementos | el primer `Recorder` sobre el almacén |
| `STORE/keys/NNNNNN.dek` | claves de datos de segmento envueltas (cifradas) | almacenes cifrados |
| `STORE/keys/payload/...` | claves de cargas útiles por interesado / por elemento | almacén de cargas útiles, si está activado |
| `~/.config/vrsi/anchor.key` | clave de anclaje de confianza cero | modo estricto, primer uso |

Todos se crean con `O_EXCL` y modo 0600. Manténgalos fuera del control de versiones (el `.gitignore` del repositorio
excluye los almacenes llamados `*-store/`, `keys/`, `payload/`, `*.key`). Haga copia de seguridad de la clave de anclaje
por separado de los almacenes.

## 5. Recomendaciones

* Ejecute los experimentos largos con el modo estricto activado; desactívelo cuando necesite tocar archivos a mano.
* Vea los paneles remotos a través de `ssh -L`, nunca exponiendo puertos.
* Mantenga desactivado el almacenamiento de cargas útiles salvo que deba conservar contenido en bruto; véase
  [gdpr.md](gdpr.md).
* Verifique antes de fiarse de los números exportados: `vrsi --zero-trust verify STORE && vrsi export ...`.
