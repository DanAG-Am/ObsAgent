# Identidad visual - ObsAgent

## 1. Esencia

ObsAgent presenta análisis de cartera con una estética de aplicación
financiera corporativa: superficies claras, datos organizados, acentos en rojo
Banamex y azul, y un hero oscuro que distingue la vista de inicio.

**Atributos:** inteligente, confiable, directa, humana y proactiva.

**Principio visual:** la información compleja debe conservar una jerarquía
visible. Las tarjetas y tablas mantienen mucho contenido legible sin saturar
la interfaz.

## 2. Paleta configurada

Los colores principales se definen en `.streamlit/config.toml`.

| Uso | Color | Hex |
|---|---|---|
| Principal y acciones | Rojo Banamex | `#C90037` |
| Fondo general | Azul grisáceo claro | `#F4F7FB` |
| Superficies y tarjetas | Blanco | `#FFFFFF` |
| Texto principal | Azul oscuro | `#102A43` |
| Enlaces | Azul | `#005A9C` |
| Bordes principales | Azul grisáceo | `#CCD9E7` |
| Fondo lateral | Azul claro | `#EAF1F8` |
| Encabezados de tablas | Azul claro | `#E8F0F8` |

La interfaz utiliza blanco como superficie secundaria dentro de las tarjetas
expandidas. El sidebar usa `#EAF1F8` y conserva texto y bordes definidos por
el tema.

El color del hero no pertenece al tema global de Streamlit. Se aplica mediante
CSS dentro de `streamlit_app.py`:

| Uso | Hex |
|---|---|
| Hero profundo | `#071522` |
| Superficie secundaria oscura | `#0B2030` |
| Texto claro | `#FFFFFF` |
| Texto secundario claro | `#DDE6E4` |
| Enlace luminoso del hero | `#80F4DC` |
| Destello rojo del gradiente | `rgba(230, 0, 60, 0.22)` |

## 3. Paleta de gráficas

Streamlit configura esta secuencia categórica:

1. `#005A9C` - azul
2. `#C90037` - rojo
3. `#007D87` - verde azulado
4. `#657B98` - azul grisáceo
5. `#744595` - violeta
6. `#B85F22` - naranja

Usar el azul como serie principal siempre que sea posible. Reservar el rojo
para énfasis, acciones críticas o indicadores negativos según el contexto.
El verde azulado sirve para diferenciar una segunda serie; el resto de colores
amplía la serie cuando existen varias categorías.

Las gráficas individuales pueden aplicar estos mismos tonos o colores semánticos
de Streamlit. No deben depender de la marca para comunicar un estado: los
estatus negativos, positivos o incompletos deben incluir texto o icono.

## 4. Tipografía

El tema actual usa:

- `font: sans-serif`
- `headingFont: sans-serif`
- Tamaños de títulos: `2.6rem`, `2rem`, `1.5rem`, `1.2rem`, `1rem` y `0.875rem`.
- Peso de métricas: `700`
- Tamaño de métricas: `2rem`

La aplicación no declara Manrope, DM Sans ni otras fuentes externas.
No descargar ni depender de fuentes adicionales sin actualizar
`.streamlit/config.toml` y este documento.

El hero usa tamaños CSS adaptativos:

- Título: `clamp(2rem, 4vw, 3.2rem)`
- Interlineado: `1.1`
- Espaciado entre letras: `-0.035em`
- Producto: `0.8rem`
- Etiqueta: `0.75rem`

## 5. Superficies y forma

- Radio base: `12px`.
- Radio de botones: `8px`.
- Bordes visibles en widgets y tarjetas según el tema.
- El hero usa radio de `26px`.
- El hero tiene una sombra amplia de `0 18px 48px rgba(7, 21, 34, 0.14)`.
- El sidebar usa una superficie azul clara separada del fondo principal.

Las tarjetas de contenido son las superficies blancas de Streamlit. Deben
conservar un espaciado amplio y legible; no convertirlas en paneles densos o
multicolor.

## 6. Hero y branding

La página de inicio muestra el hero completo:

> Claridad para decidir. Inteligencia para actuar.

El hero combina:

- fondo degradado azul oscuro;
- destello rojo Banamex en la esquina superior derecha;
- etiqueta en verde claro `#80F4DC`;
- texto secundario claro `#DDE6E4`;
- el identificador `ObsAgent · Inteligencia de cartera`.

La aplicación incluye el logo de Banamex mediante `st.logo`. Mantenerlo
visible sin modificar su proporción ni usarlo como sustituto del nombre
ObsAgent.

En las otras pestañas se oculta el hero completo y se conserva la identidad
mediante el sidebar y el tema visual.

## 7. Iconografía y controles

Usar iconos de Material disponibles en Streamlit mediante
`:material/nombre_del_icono:`. Mantener una familia visual consistente:

- Inicio y navegación: `analytics`, `fact_check`, `forum`, `monitoring`.
- Detección de fraude: `security`.
- Acciones: `arrow_forward`.
- Contenido: `build`, `route`, `menu_book`, `tune`, `shield`.

No mezclar emojis con iconos de interfaz ni utilizar iconografía decorativa
dentro de las cifras o tablas.

Los botones principales usan el rojo configurado como color primario. Los
botones secundarios pueden conservar el estilo neutro de Streamlit.

## 8. Visualización de datos

- Priorizar tablas, tarjetas KPI y gráficas con título y contexto.
- Mostrar unidades, periodo, cosecha y filtros junto a cada cifra.
- No usar solamente color para indicar estados.
- Etiquetar clasificaciones, filtros y advertencias.
- Evitar declarar una relación causal en indicadores o rutas de decisión.
- Las gráficas usan rojo, azul y verde azulado solo dentro de la paleta
  configurada o con una diferencia semántica explícita.

La visualización debe comunicar magnitud y alcance. En el panel de cartera,
el KPI visible y los filtros seleccionados forman parte del contexto de una
gráfica o exportación.

## 9. Voz y microcopy

La interfaz está en español y usa mensajes directos:

- "Explora tu cartera y convierte los datos en respuestas basadas en evidencia."
- "Iniciar análisis"
- "Abrir panel"
- "Analizar transacciones"

Escribir frases breves, operativas y orientadas a decisión. Explicar el alcance
cuando exista una limitación, como un contexto recortado, OCR no disponible,
datos incompletos o una clasificación que no confirma fraude.

Evitar tecnicismos innecesarios y afirmaciones sin datos visibles.

## 10. Movimiento y accesibilidad

El hero utiliza una transición de entrada de `220 ms`:

- entrada de opacidad desde `0.85`;
- desplazamiento vertical desde `4px`;
- respeta `prefers-reduced-motion`.

Las pantallas deben conservar:

- contraste suficiente entre texto y fondo;
- foco visible en controles;
- estado textual además del color;
- etiquetas visibles en widgets;
- jerarquía móvil con título, estado, KPIs y hallazgos antes que detalles.
