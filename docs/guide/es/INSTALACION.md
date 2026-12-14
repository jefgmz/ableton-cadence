# Instalar Cadence

Cadence es un asistente de producción musical para Ableton Live. Funciona como un servidor MCP con
el que habla Claude (Claude Desktop o Claude Code), más un pequeño Remote Script que corre dentro de
Live.

```
Claude ──MCP──▶ servidor Cadence (Python, en tu computadora) ──socket local──▶ Remote Script dentro de Live
```

Todo se queda en tu máquina. El servidor no hace llamadas propias a IA ni recopila datos.

*English version: [../en/INSTALL.md](../en/INSTALL.md)*

## Qué necesitas

| | |
|---|---|
| Ableton Live | 11 o 12. Verificado en **Live 11.3.22 Suite, macOS**. Live 12 y Windows deberían funcionar, pero aún no están verificados |
| Claude | Claude Desktop o Claude Code |
| uv | Solo para la instalación por línea de comandos (no para el paquete de un clic): [docs.astral.sh/uv](https://docs.astral.sh/uv/). En macOS: `curl -LsSf https://astral.sh/uv/install.sh \| sh` |

No necesitas una edición concreta de Live, ningún plugin ni pack de sonidos. Cadence usa los
dispositivos nativos de tu edición y te avisa cuando tiene que sustituir un sonido.

## Lo más rápido: un clic en Claude Desktop

1. Descarga `cadence-<versión>.mcpb` desde la [última versión](https://github.com/jefgmz/ableton-cadence/releases/latest).
2. Ábrelo (doble clic, o arrástralo sobre Claude Desktop) y elige **Instalar**. Claude Desktop pone Python y las
   dependencias por su cuenta. Puedes elegir el conjunto de herramientas (se recomienda standard).
3. En un chat, pide: *"Prepara Cadence en Live."* Claude te muestra dónde va el Remote Script y lo instala cuando
   aceptas (la herramienta `install_remote_script`).
4. **Cierra Live del todo y vuelve a abrirlo**, y en **Settings → Link, Tempo & MIDI → Control Surface** elige
   **AbletonCreativeAssistant** (Input y Output: None).
5. Pregunta: *"¿Qué tengo abierto en Live?"*

Eso es todo. El resto de esta página es la instalación por línea de comandos (Claude Code, otras configuraciones,
desarrollo).

## 1. Comprueba que arranca

```bash
uvx --from ableton-cadence cadence --version
```

La primera vez descarga Cadence desde PyPI a la caché de uv, lo que puede tardar un minuto. Para probar el código
más reciente que aún no se publicó, cambia `--from ableton-cadence` por
`--from git+https://github.com/jefgmz/ableton-cadence` en todos los comandos de esta página.

## 2. Instala el Remote Script en Live

```bash
uvx --from ableton-cadence cadence-install
```

Copia el script a la carpeta `Remote Scripts` de tu User Library, que encuentra a partir de las
preferencias de Live. Si ya había una copia anterior, primero la respalda como `__init__.py.bak`.

Después:

1. **Cierra Live del todo y vuelve a abrirlo.** Live solo carga un script nuevo o actualizado al
   arrancar. Apagar y encender la superficie de control no basta.
2. En Live, abre **Settings → Link, Tempo & MIDI**. En **Control Surface**, elige
   **AbletonCreativeAssistant**, con Input y Output en **None**.

## 3. Conecta Claude

### Claude Desktop

Abre la configuración desde **Claude → Settings → Developer → Edit Config**. El archivo es
`~/Library/Application Support/Claude/claude_desktop_config.json` en macOS y
`%APPDATA%\Claude\claude_desktop_config.json` en Windows. Añade Cadence dentro de `mcpServers`:

```json
{
  "mcpServers": {
    "Cadence": {
      "command": "uvx",
      "args": ["--from", "ableton-cadence", "cadence", "--profile", "standard"]
    }
  }
}
```

- Claude Desktop arranca los servidores con un PATH reducido. Si no encuentra `uvx`, pon la ruta
  completa en `command`; `which uvx` te la muestra (suele ser `~/.local/bin/uvx`).
- **Si tenías configurado el `AbletonMCP` original (`uvx ableton-mcp`), quítalo.** No puede hablar
  con este Remote Script, y los dos servidores usarían el mismo puerto.
- Cierra Claude Desktop (Cmd+Q) y vuelve a abrirlo.

### Claude Code

```bash
claude mcp add cadence -- uvx --from ableton-cadence cadence --profile standard
```

La pestaña Code de la app de escritorio de Claude usa los servidores configurados en Claude Desktop.

## 4. Verifica

```bash
uvx --from ableton-cadence cadence --check
```

Te muestra:
- la versión;
- el perfil de herramientas;
- la carpeta de datos;
- el Remote Script que encontró en tu User Library;
- si Live responde, y qué versión del Remote Script está usando Live de verdad.

En Claude, pregunta: *"¿Qué tengo abierto en Live y qué puede hacer esta configuración?"*

## Perfiles de herramientas

Cadence ofrece 50 herramientas. Algunos clientes funcionan mejor con menos, así que hay tres
perfiles:

| Perfil | Herramientas | Para |
|---|---|---|
| `essentials` | 19 | Configurar, empezar tracks, escuchar, arreglar, pedir ayuda, aprobar y deshacer |
| `standard` | 34 | Además: edición, dispositivos, automatización y explicaciones (recomendado) |
| `full` | 50 | Todo, incluidas las plantillas que guardas, importas y exportas |

Elige uno con `--profile`, con la variable de entorno `ACA_TOOL_PROFILE` o con `"tool_profile"` en
tu perfil de productor. Por defecto se usa `standard`; usa `full` para las 50 herramientas. Todo lo demás que puedes ajustar (modos, sonidos
preferidos, carpetas, variables de entorno) está en [CONFIGURACION.md](CONFIGURACION.md).

## Extras opcionales

- **Análisis de audio**: volumen en LUFS y espectro de un WAV exportado. Añade
  `--with "aca-audio @ git+https://github.com/jefgmz/ableton-cadence#subdirectory=packages/aca-audio"`
  después de `uvx`. Sin él, Cadence dice con claridad que no puede analizar audio.
- **App companion (beta)**: una ventana local para la configuración inicial, las plantillas y tu
  perfil de estudio. Se abre con `uvx --from ableton-cadence cadence-companion`.

## Desde un clon (para desarrollo)

```bash
git clone https://github.com/jefgmz/ableton-cadence.git
cd ableton-cadence
uv sync
uv run cadence-install
uv run cadence --check
./scripts/check.sh            # pruebas, tipos, reglas de capas
```

En Claude Desktop, usa `"command": "uv"` y
`"args": ["run", "--directory", "/ruta/a/ableton-cadence", "cadence"]`.

## Actualizar

```bash
uvx --refresh --from ableton-cadence cadence-install
```

Después reinicia Live y reinicia Claude Desktop (Cmd+Q). Si `--check` o `get_session_status` dicen
que las versiones no coinciden, también te dicen qué lado reiniciar.

## Desinstalar

1. Quita la entrada `Cadence` de la configuración de Claude.
2. En Live, pon la superficie de control en None y borra
   `User Library/Remote Scripts/AbletonCreativeAssistant`.
3. Si quieres, borra la carpeta de datos: `~/Library/Application Support/AbletonCreativeAssistant`
   en macOS, `%APPDATA%\AbletonCreativeAssistant` en Windows.

## Problemas frecuentes

| Lo que ves | Qué hacer |
|---|---|
| "Ableton Live is not reachable" | Abre Live, revisa la superficie de control (paso 2) y reinicia Live después de instalar |
| "Bridge token missing or wrong" | Vuelve a correr `cadence-install` y reinicia Live |
| `--check` dice que Live corre un Remote Script más viejo | Reinicia Live (apagar y encender la superficie de control no lo recarga) |
| Dice que el Remote Script es más nuevo que el servidor | Reinicia Claude Desktop para que cargue el servidor actualizado |
| Claude muestra herramientas como `submit_intent` o `load_drum_kit` | Es el paquete `AbletonMCP` original: quítalo de la configuración |
| Se reemplaza un sonido que pediste | El plan muestra la sustitución antes de construir nada; es un sonido que este Live no tiene, así que elige otro o aprueba el nativo |
| `uvx` dice que no encuentra git | Instala git (`xcode-select --install` en macOS, [git-scm.com](https://git-scm.com/) en Windows) |

Siguiente: [USO.md](USO.md) · [CONFIGURACION.md](CONFIGURACION.md).
