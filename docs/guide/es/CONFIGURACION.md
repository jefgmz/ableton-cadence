# Configurar Cadence

Cadence funciona sin configurar nada. Todo lo de esta página es opcional: sirve para elegir cuánto puede hacer
Claude sin preguntar, qué sonidos prefieres, cuántas herramientas ofrecer y dónde se guardan los archivos.

*English version: [../en/CONFIGURATION.md](../en/CONFIGURATION.md)*

## Dónde guarda Cadence sus archivos

| Sistema | Carpeta de datos |
|---|---|
| macOS | `~/Library/Application Support/AbletonCreativeAssistant` |
| Windows | `%APPDATA%\AbletonCreativeAssistant` |
| Linux | `~/.local/share/AbletonCreativeAssistant` |

`cadence --check` muestra la carpeta que se está usando. Dentro hay:

| Ruta | Qué es |
|---|---|
| `profile.json` | Tu perfil de productor (abajo) |
| `templates/` | Plantillas que guardaste o importaste, y sus presets |
| `styles/`, `patterns/` | Tus propios estilos y patrones MIDI (mismo formato que los incluidos) |
| `exports/` | Archivos MIDI y plantillas que exportaste |
| `journal/` | El registro local de lo que hizo cada plan (30 días; sirve para el estado y para deshacer) |
| `bridge_token` | El secreto compartido con el Remote Script (solo lo puede leer tu usuario) |

El nombre de la carpeta es el nombre técnico anterior del proyecto; se mantiene para no perder datos de instalaciones existentes.

## Perfil de productor (`profile.json`)

Crea el archivo en la carpeta de datos (o llena **My Studio** en la app companion). Todos los campos son opcionales:

```json
{
  "level": "intermediate",
  "mode": "copilot",
  "max_mode": "copilot",
  "tool_profile": "standard",
  "favourite_genres": ["reggae", "latin"],
  "sound_map": {
    "bass": ["Upright Bass", "Skanker Bass"],
    "Organ": ["Organ Soft"],
    "drum_kit": ["Selectah Kit"]
  },
  "plugins": ["Serum"],
  "language": "es"
}
```

| Campo | Valores | Qué cambia |
|---|---|---|
| `level` | `beginner`, `intermediate`, `advanced` | Cuánto se explica y qué tan completas son las plantillas |
| `mode` | `guided`, `copilot`, `autopilot` | Cuándo pregunta Claude antes de cambiar tu set (por defecto `copilot`: muestra el plan y pregunta) |
| `max_mode` | los mismos | El tope que impone el servidor. **`autopilot` solo es posible si lo pones aquí** |
| `allow_substitutions_in_autopilot` | `true` / `false` | En autopilot, si un plan puede cargar un sonido de otro carácter sin preguntar (por defecto `false`) |
| `tool_profile` | `essentials`, `standard`, `full` | Cuántas herramientas ve Claude (abajo) |
| `sound_map` | rol, nombre de pista o función → nombres de dispositivos | Tus sonidos preferidos; las plantillas los prueban primero. La clave puede ser un rol (`bass`, `chords`, `keys`, `pad`, `lead`, `drums`), el nombre de una pista de plantilla (`Organ`) o una función (`drum_kit`, `synth_bass`, `organ`) |
| `favourite_genres`, `workflows`, `equipment`, `plugins` | listas de texto | Contexto para las sugerencias; los plugins nunca son obligatorios |
| `language` | por ejemplo `es`, `en` | El idioma en que prefieres las respuestas |

Borrar o reemplazar contenido siempre pide confirmación, en cualquier modo y diga lo que diga el perfil.

## Perfiles de herramientas

| Perfil | Herramientas | Para |
|---|---|---|
| `essentials` | 18 | Empezar tracks, escuchar, arreglar, pedir ayuda, aprobar y deshacer |
| `standard` | 33 | Además: edición, dispositivos, automatización y explicaciones (recomendado) |
| `full` | 49 | Todo, incluido guardar, importar y exportar plantillas |

Elígelo con `cadence --profile standard` en la configuración de tu cliente MCP, con la variable `ACA_TOOL_PROFILE`
o con `tool_profile` en el perfil, en ese orden de prioridad. Por defecto: `full`.

## Variables de entorno

Ponlas en la entrada del servidor en tu cliente MCP (`"env": {...}` en la configuración de Claude Desktop) o en tu terminal.

| Variable | Por defecto | Qué hace |
|---|---|---|
| `ACA_TOOL_PROFILE` | `full` | Perfil de herramientas (arriba) |
| `ACA_DATA_DIR` | según el sistema (arriba) | Usar otra carpeta de datos |
| `ACA_TEMPLATES_DIR` | `<datos>/templates` | Usar otra carpeta para tus plantillas |
| `ACA_LIVE_HOST` | `127.0.0.1` | Dónde está Live. Dentro de Live también amplía dónde escucha el Remote Script: solo para dos máquinas en una red de confianza |
| `ACA_LIVE_PORT` | `9877` | El puerto al que se conecta el servidor (el Remote Script escucha en el 9877) |
| `ACA_BRIDGE_TOKEN` | el de `bridge_token` | Reemplaza el secreto compartido (pruebas, configuraciones especiales) |
| `ACA_SKIP_SCRIPT_INSTALL` | sin definir | Con `1`, `cadence-install` no copia el script |
| `ACA_COMPANION_TOKEN` | aleatorio en cada inicio | Llave fija para la app companion (vistas previas, pruebas) |

Ejemplo de entrada en Claude Desktop con menos herramientas:

```json
"Cadence": {
  "command": "uvx",
  "args": ["--from", "git+https://github.com/jefgmz/ableton-cadence", "cadence"],
  "env": {"ACA_TOOL_PROFILE": "essentials"}
}
```

## Opciones del instalador

`cadence-install` encuentra la User Library de Live a partir de sus preferencias. Opciones:

```bash
cadence-install --help
cadence-install --rotate-token      # nuevo secreto del puente (después reinicia Live)
```

## Tus propios estilos, patrones y plantillas

- **Estilos**: un JSON en `<datos>/styles/` puede extender un estilo incluido con `"base": "reggae"` y cambiar solo
  lo que difiere. `list_styles` avisa de los archivos que no son válidos.
- **Patrones**: archivos JSON en `<datos>/patterns/` con el formato de `src/aca/data/patterns/` (rejillas de pasos
  para batería, o eventos relativos al acorde). Aparecen en `generate_part`.
- **Plantillas**: `save_template` (desde Claude) o el navegador de plantillas de la companion; `import_template` y
  `export_template` para compartirlas como `.json`.

Los formatos están documentados en [CREATIVE_ENGINE.md](../../CREATIVE_ENGINE.md) y
[TEMPLATE_BUILDER.md](../../TEMPLATE_BUILDER.md).

## Ajustes de la app companion

La companion (`cadence-companion`) tiene una página de ajustes para la conexión con Live (host, puerto, tiempo de
espera), las confirmaciones, el registro y el nivel de la interfaz; se guardan en la carpeta de datos. Usa el mismo
perfil y las mismas reglas de aprobación que Claude.
