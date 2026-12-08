# Usar Cadence

Le hablas a Claude con tus propias palabras y Cadence hace el trabajo en Live. Esta página explica
cómo ocurren los cambios y te da peticiones para empezar, tanto si estás empezando como si ya
produces.

*English version: [../en/USAGE.md](../en/USAGE.md)*

## Cómo ocurren los cambios

1. **Nada cambia sin un plan.** Cuando algo cambiaría tu set, Claude primero te muestra el plan:
   qué se va a crear, qué sonidos se cargan, si hay alguna sustitución y qué tendrás que hacer a
   mano.
2. **Tú apruebas.** En el modo por defecto (copilot), el plan solo corre cuando aceptas. Borrar o
   reemplazar contenido siempre vuelve a preguntar, en cualquier modo.
3. **Cada paso se comprueba.** Después de cada paso, Cadence lee Live de vuelta y te dice qué pasó
   de verdad. Si un paso crítico falla, se deshace todo lo que hizo ese plan.
4. **Puedes deshacer.** "Deshaz lo último" quita lo que creó el último plan y devuelve lo que
   cambió: nombres, tempo, tonalidad, notas, automatización y clips del Arrangement.
5. **Tu trabajo no se toca.** Las pistas nuevas van después de las tuyas, las escenas nuevas
   después de la última que uses, y nunca se pisa material que ya esté en el Arrangement.

**Los modos** deciden cuándo pregunta Claude:
- *guided*: explica y pregunta cada vez;
- *copilot*: muestra el plan y luego pregunta (el modo por defecto);
- *autopilot*: corre los planes sin preguntar. Solo está disponible si lo permites en tu perfil de
  productor, y borrar sigue preguntando.

**Los niveles** (principiante, intermedio, avanzado) deciden cuánto se explica y qué tan completas
son las plantillas. Dile tu nivel a Claude o ponlo en My Studio, en la app companion.

## Primera sesión: cinco peticiones

1. *"¿Qué tengo abierto en Live y qué puede hacer esta configuración?"*
2. *"Hazme un plan de deep house en La menor a 122 BPM, pero no lo construyas todavía."*
3. *"Construye la plantilla de techno para principiante, añadiéndola a mi set."* Claude te muestra
   el plan; di que sí.
4. *"Haz que suene el primer clip para escucharlo y luego páralo."*
5. *"Deshaz eso."*

## Si estás empezando

| Quieres | Dile algo como |
|---|---|
| Un punto de partida | "Muéstrame las plantillas para principiantes" · "Arma una canción pop conmigo, paso a paso" |
| Una idea a partir de palabras | "Quiero algo tranquilo, lo-fi, a unos 80 BPM" (en español o en inglés) |
| Una sola parte | "Dame una línea de bajo reggae en La menor" · "Hazme un beat four-on-the-floor en una pista nueva" |
| Escuchar antes de decidir | "Déjame oír la escena 2" · "Para" |
| Aprender | "Enséñame cómo funcionan las progresiones de acordes" · "¿Qué es una pista de retorno?" · "Dame un ejercicio con mi propio proyecto" |
| Ayuda con un problema | "Mi bajo suena embarrado" · "Mi beat suena robótico" · "Esto se está poniendo aburrido" |
| Una revisión | "Revisa mi proyecto" (solo lectura: nombres, arreglo, tonalidad, instrumentos que faltan...) |

Cadence lee tu sesión: nombres de pistas, dispositivos, clips y notas MIDI. **No puede oír el
audio.** Cuando algo solo se puede juzgar de oído, como el barro, la aspereza o el volumen, te lo
dice y te da en qué fijarte al escuchar.

## Si ya produces

| Quieres | Dile algo como |
|---|---|
| Trabajar sobre lo seleccionado | "Varía el clip seleccionado con ghost notes, en un slot nuevo" · "Humaniza este clip en su sitio" |
| Partes que encajen con tu canción | "Escribe un órgano bubble en una pista nueva para todas mis escenas" (un solo plan: cada clip sigue los acordes y la duración de su escena, más suave en intros y versos, y nunca encima de un clip que ya exista) |
| Feel | "Ponle swing de 56%" · "Déjalo cuadrado" (todas las partes de una canción comparten el mismo swing) |
| Control exacto | "Pon 124 BPM, 4/4, tonalidad Fa menor" · "Carga Drift y un Auto Filter en la pista 3" |
| Builds y transiciones | "Añade un barrido de filtro hacia arriba en los últimos 8 tiempos de mi clip de build" · "Haz un fade out del pad en el outro" |
| Un Arrangement | "Pasa mis escenas al Arrangement con un locator por sección" |
| Plantillas a tu manera | "Previsualiza la plantilla de house en nivel avanzado sin el pad y construye solo el grupo Drums" |
| Tus propias configuraciones | "Guarda mi set actual como plantilla llamada Club Starter" · "Expórtala para compartirla" |
| Tus sonidos primero | Añade tus dispositivos preferidos por rol (un mapa de sonidos) en la app companion o en tu perfil de productor |
| Velocidad | Permite autopilot en tu perfil para los planes que no cambian ningún sonido; borrar sigue preguntando |

## Qué puede y qué no puede hacer Cadence en Live

| Puede | No puede (la API de Live no lo permite) |
|---|---|
| Crear pistas, clips, escenas, retornos y envíos | Crear grupos: te dice qué pistas agrupar con Cmd+G (Ctrl+G) |
| Cargar dispositivos y presets nativos, y ajustar parámetros | Configurar ruteo de entradas y salidas: te da los pasos |
| Escribir y editar MIDI en clips de Session | Escribir automatización de pista en el Arrangement (las envolventes de clip sí funcionan) |
| Escribir automatización de clip: barridos de filtro y fades | Poner nombre a los locators en Live 11 (Live los numera) |
| Copiar escenas al Arrangement con locators | Guardar o exportar tu set |
| Lanzar y parar clips y escenas para escucharlos | Oír el audio (el análisis de un WAV exportado es opcional) |

## La música generada es un borrador

Los patrones, progresiones y plantillas siguen las convenciones de cada género y se revisan con
reglas, pero las reglas no oyen. Todo lo generado se marca como borrador: escucha, quédate con lo
que funciona y cambia lo demás.

## App companion (beta)

```bash
uvx --from git+https://github.com/jefgmz/ableton-cadence cadence-companion
```

Se abre en tu navegador y ofrece:
- configuración guiada;
- estado de la conexión;
- un navegador de plantillas con vista previa;
- tu perfil de estudio (equipo, plugins, géneros, nivel);
- ajustes.

Usa las mismas reglas de aprobación que Claude.

## Privacidad

Cadence solo habla con Live en tu propia máquina (127.0.0.1). Informa el nombre del archivo del
set, nunca su carpeta; no envía nada a ningún sitio; y no hace llamadas propias a IA. Tu perfil,
tus plantillas y el registro de operaciones de 30 días se quedan en tu carpeta de datos.
