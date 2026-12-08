# Product brief — Ableton Creative Assistant (v2, Nov 2026)

The owner's brief, kept as written. It is the reference for what the product must be.
Where the project deliberately departs from it, the reason is recorded in `DECISIONS.md`:
- §10 asks for TypeScript for the main application and MCP server → kept in Python with strict
  typing (D2, reaffirmed in D14 by the owner after reading this brief).

---

## 1. Product Vision
Build a universal AI-powered music production assistant for Ableton Live.
The product connects AI assistants to Ableton through the Model Context Protocol (MCP), enabling users to create, organize, understand and improve music projects using natural language and intelligent production workflows.
The product must help musicians turn creative intentions into actual, editable Ableton projects.
It must solve five major problems:

1. Starting a project from scratch.
2. Developing musical ideas.
3. Building and customizing production templates.
4. Learning music production and Ableton.
5. Improving and accelerating existing workflows.

This is not simply an MCP server that exposes DAW commands.
Its primary differentiator is a musical intelligence layer that understands creative intentions and translates them into useful, coherent and executable production workflows.

## 2. Product Positioning
Product name: Ableton Creative Assistant.
Tagline: Your creative partner inside Ableton.
Core promise: Less time setting up. More time making music.
The product should feel like an intelligent production partner rather than a technical chatbot.

## 3. Target Audience
Support three experience levels.

**Beginners** — users who are learning Ableton; have limited music theory knowledge; struggle with
empty projects; need practical examples; need explanations of production concepts; want to learn by
creating actual music.

**Intermediate producers** — users who understand the basics of production; want to improve their
workflow; need inspiration; want better arrangements; want to explore new genres; need faster ways
to create musical elements.

**Advanced producers** — users who understand professional production workflows; want to automate
repetitive tasks; need precise control over projects; want sophisticated MIDI generation; need
complex templates and arrangements; want advanced creative experimentation.

The system must adapt its responses and execution behavior to the user's experience level.

## 4. Universal Compatibility Requirements
The product must be designed for a broad user base. Do not assume: a specific operating system,
computer manufacturer, processor architecture, Ableton version, Ableton edition, audio interface,
MIDI controller, instrument manufacturer, plugin format, plugin vendor, music genre or AI provider.

Support different environments through capability detection and modular integrations.
Platform-specific functionality must be isolated behind adapters.
Never hardcode a personal hardware or software configuration into core product logic.

## 5. DAW Compatibility
Ableton Live is the initial and primary DAW target.
Design the integration architecture to support multiple Live versions.
Do not assume that Live 11 and Live 12 expose identical capabilities.
Build a capability detection system that identifies: DAW version; available integration methods;
supported operations; device access; MIDI editing capabilities; Arrangement capabilities;
Session View capabilities; available optional features.
The product must clearly communicate unsupported functionality.
Do not promise compatibility until verified.

## 6. Plugin and Instrument Independence
The system must not depend on specific third-party plugin manufacturers.
Support: native Ableton instruments; native Ableton audio effects; native Ableton MIDI effects;
third-party plugins when detectable and accessible; user-selected instruments; external hardware
workflows where supported.
Build a device discovery and capability resolution system.
If a requested plugin is unavailable:
1. Identify the missing dependency.
2. Explain the limitation.
3. Offer compatible alternatives.
4. Ask before substituting when the musical result could change significantly.

Never silently substitute instruments.

## 7. Core Product Modules
- **A. Quick Start** — turn natural-language ideas into initial Ableton projects.
- **B. Idea Generator** — generate musical starting points, grooves, melodies, basslines and harmonic ideas.
- **C. Template Builder** — create reusable, customizable production templates.
- **D. Music Coach** — teach music production through contextual explanations and practical exercises.
- **E. Project Doctor** — analyze existing projects and suggest improvements.
- **F. Workflow Assistant** — translate natural-language requests into reliable Ableton operations.
- **G. Creative Engine** — understand musical intentions and transform them into production plans.

## 8. Product Experience
Provide three execution modes:
- **GUIDED:** explain actions and teach the user.
- **COPILOT:** suggest operations and request approval when appropriate.
- **AUTOPILOT:** execute authorized workflows with minimal interruptions.

The user must retain control over destructive or high-impact operations.

## 9. Technical Principles
Platform-independent core architecture. Modular DAW integration. Provider-independent AI
architecture. Type-safe interfaces. Deterministic music generation where appropriate. Validated
production plans. Structured operation results. Reliable error handling. Non-destructive execution.
Local-first processing where practical. Extensible template and genre libraries.
The musical logic must not depend on the MCP transport.
The application must not depend on a single AI model.

## 10. Engineering Standards
Use: TypeScript for the main application and MCP server *(see D14)*; appropriate integration
languages based on verified DAW APIs; strict typing; explicit validation; modular architecture;
automated tests; clear documentation; secure communication; maintainable dependencies.
Choose frameworks and dependencies based on actual requirements, not personal preference.

## 11. Development Rules
Before implementing: inspect the repository; review the existing architecture; research official
documentation; inspect reusable integrations; identify compatibility constraints; document
architectural decisions.
Never invent API capabilities. Never fake successful operations. Never overwrite or delete user
content without authorization. Never implement platform-specific assumptions in universal modules.
Challenge weak architectural decisions. Prioritize reliability and musical quality over feature count.

## 12. Definition of Success
A user should be able to request:
"I want to create a melodic house track with an atmospheric intro, a strong groove and an emotional breakdown."
The assistant should:
1. Understand the musical request.
2. Interpret its creative characteristics.
3. Build a coherent musical plan.
4. Identify available instruments and capabilities.
5. Generate useful musical content.
6. Create an editable Ableton project.
7. Verify the operations.
8. Explain the next steps when useful.

The result must be a functional, editable and musically useful project.

## 13. Claude Code Responsibilities
Act as senior software architect, MCP developer, DAW integration engineer, music theory specialist,
music production workflow designer, product designer and QA engineer.
Work incrementally. Do not implement the entire product in one pass. Maintain project documentation.
Do not blindly agree with proposed technical decisions. When an approach is unreliable, explain why
and propose alternatives.
