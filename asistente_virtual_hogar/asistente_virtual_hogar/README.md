# Asistente Virtual de Hogar

Proyecto base en Python para crear un asistente virtual que controle inventario de alimentos, registre compras y consumos, genere alertas y recuerde preferencias del usuario.

## Funciones incluidas en esta versión

- Registro y consulta de productos.
- Registro de compras y aumento automático de stock.
- Registro de consumo y descuento automático de stock.
- Alertas de stock bajo.
- Alertas de productos próximos a vencer.
- Memoria básica para guardar preferencias del usuario.
- Chat inicial por reglas para ejecutar comandos simples.
- Base de datos SQLite local.

## Estructura

```text
asistente_virtual_hogar/
├── app/
│   ├── main.py
│   ├── database/
│   ├── models/
│   ├── routes/
│   ├── services/
│   └── utils/
├── tests/
├── requirements.txt
└── README.md
```

## Cómo abrirlo en Visual Studio

1. Abre Visual Studio.
2. Crea o abre una carpeta local.
3. Copia el contenido del proyecto.
4. Instala la carga de trabajo de Python si aún no la tienes.
5. Abre la terminal dentro del proyecto.

## Instalación

```bash
python -m venv .venv
```

En Windows:

```bash
.venv\Scripts\activate
pip install -r requirements.txt
```

## Ejecución

```bash
uvicorn app.main:app --reload
```

Luego abre:

- API: http://127.0.0.1:8000
- Swagger: http://127.0.0.1:8000/docs
- Voz: http://127.0.0.1:8000/voz

## Acceso desde celular/tablet sin tener la PC encendida

Para que funcione siempre desde un link, debes desplegarlo en la nube.

### Opción recomendada: Render

El proyecto ya incluye `render.yaml` para desplegar web + base de datos PostgreSQL.

1. Sube este proyecto a un repositorio de GitHub.
2. En Render, elige **New +** → **Blueprint**.
3. Conecta tu repo y confirma el despliegue.
4. Render creará automáticamente:
  - Servicio web `asistente-virtual-hogar`.
  - Base de datos `asistente-virtual-hogar-db`.
5. Cuando termine, abre la URL pública que te da Render.

Endpoints en producción:

- API raíz: `https://tu-app.onrender.com/`
- Swagger: `https://tu-app.onrender.com/docs`
- Interfaz de voz: `https://tu-app.onrender.com/voz`

### Nota importante para voz en móvil

El reconocimiento de voz del navegador requiere HTTPS en la mayoría de dispositivos móviles. Render ya entrega HTTPS, por eso `/voz` funciona mejor allí que en red local sin certificado.

## Configurar OpenAI

Con `OPENAI_API_KEY` configurada, OpenAI interpreta los mensajes del chat como primera opción, incluso las órdenes claras; las reglas locales quedan como respaldo si la API no está disponible o no logra interpretar el mensaje. La enseñanza explícita de vocabulario y las confirmaciones pendientes se procesan localmente para proteger esos flujos. Sin la clave, el chat usa las reglas locales.

En Render, agrega:

- `OPENAI_API_KEY`: clave secreta de OpenAI.
- `OPENAI_MODEL`: opcional; por defecto usa `gpt-4o-mini`.

Ejemplos que OpenAI puede adaptar:

- `Pon tres botellas de leche en la cocina`
- `Hoy compré dos panes y me costaron 8 soles`
- `Ya gasté una lata de atún`
- `Cambia el arroz al estante superior`

OpenAI convierte el mensaje en una intención estructurada. La modificación real sigue pasando por los servicios locales de inventario, compras y memoria.

Consulta `/chat/status` para comprobar si el servidor detecta una clave configurada y qué modelo tiene seleccionado. Esto no valida que la clave sea válida ni que tenga crédito. Al interpretar cada mensaje con OpenAI, pueden aumentar el costo y el tiempo de respuesta.

Las interfaces `/voz` y `/panel` conservan un `conversation_id` para que mensajes de la misma conversación compartan contexto, por ejemplo «agrega 5 kilos de azúcar» seguido de «también 3 de arroz». El servidor envía hasta los 20 mensajes recientes al intérprete y conserva hasta 100 mensajes por conversación. El contexto es independiente entre IDs; usa «Limpiar historial» en voz o «Nueva conversación» en el panel para borrar el anterior. Los clientes de la API deben reutilizar el `conversation_id` recibido en la respuesta.

## Catálogo maestro y aprendizaje del usuario

El catálogo de productos está empaquetado en `app/data/product_catalog.json` e incluye las 251 entradas del catálogo maestro compartido. Se usa para sugerir categoría y unidades al crear productos; la configuración ya guardada para cada producto tiene prioridad sobre los valores iniciales del catálogo.

Los productos nuevos se clasifican con el catálogo, y al iniciar la aplicación se completan las categorías genéricas de productos existentes cuando hay una coincidencia. Las menestras como lentejas, frejoles y garbanzos se distinguen dentro de Abarrotes. «Hortalizas», «verduras» y «vegetales» se reconocen como la misma categoría.

Puedes consultar por categoría y ubicación, por ejemplo: «¿Qué frutas tengo en el refrigerador?» o «¿Qué menestras tengo?». Estas consultas solo muestran productos con stock mayor que cero y, si indicas una ubicación, también filtran por ella. Las ubicaciones comunes incluyen refrigerador/refri/nevera, congelador, cocina y despensa.

La unidad de compra y la unidad de inventario son independientes. Un producto puede tener varias presentaciones de compra, cada una con su propio factor de conversión. Los factores fijos se aplican automáticamente. Si el catálogo marca el contenido como variable, el chat pregunta cuánto trae el empaque; guarda la respuesta y pide confirmación antes de reutilizarla en otra compra.

Puedes enseñarle vocabulario de tu hogar con frases como «cuando diga manzanita, me refiero a manzana roja» o «cuando diga hielera, me refiero a refrigerador». Guarda la equivalencia y la aplica en mensajes posteriores para interpretar nombres de productos, acciones, unidades o ubicaciones. Si vuelves a enseñar la misma palabra con otro significado, actualiza lo aprendido.

Con `OPENAI_API_KEY` configurada, el intérprete también puede aprender automáticamente equivalencias nuevas cuando el mensaje permite inferirlas con alta confianza y apuntan a productos, categorías, acciones, unidades o ubicaciones conocidas. Las propuestas se validan antes de guardarse; no se reemplazan equivalencias existentes ni se aceptan destinos desconocidos o de baja confianza. Sin la clave, sigue disponible la enseñanza explícita, pero no la inferencia automática.

OpenAI no se reentrena automáticamente con cada conversación. El vocabulario aprendido se aplica localmente antes de interpretar mensajes futuros; si se necesita OpenAI, recibe el mensaje ya normalizado, además del inventario, las unidades y factores guardados, las memorias explícitas y las entradas relevantes del catálogo. Las equivalencias se conservan en la base de datos para futuras conversaciones.

Ejemplo de producto con más de una presentación de compra:

```json
{
  "name": "Arroz",
  "category": "Abarrotes",
  "unit": "kilo",
  "purchase_unit": "saco",
  "conversion_factor": 50,
  "conversion_is_variable": false,
  "purchase_units": [
    {
      "unit": "saco",
      "conversion_factor": 50,
      "conversion_is_variable": false,
      "is_default": true
    },
    {
      "unit": "bolsa",
      "conversion_factor": 5,
      "conversion_is_variable": false,
      "is_default": false
    }
  ]
}
```

Los productos existentes se migran al iniciar la aplicación: su unidad anterior se conserva como unidad de compra e inventario, y sus compras previas mantienen las cantidades registradas.

## Configurar WhatsApp automático con Meta

El proyecto usa directamente WhatsApp Cloud API de Meta, sin Twilio ni otro intermediario.

En Meta for Developers:

1. Crea una app y agrega el producto WhatsApp.
2. Vincula o registra el número de WhatsApp Business.
3. Copia el Phone Number ID y genera un Access Token permanente.
4. Configura el webhook con `https://TU-DOMINIO.onrender.com/integrations/whatsapp/webhook`.

En Render, configura:

- `META_WHATSAPP_ACCESS_TOKEN`
- `META_WHATSAPP_PHONE_NUMBER_ID`
- `META_WHATSAPP_API_VERSION`: opcional, por defecto `v23.0`
- `META_WHATSAPP_VERIFY_TOKEN`: coincide con el token usado en Meta.
- `META_WHATSAPP_APP_SECRET`: opcional, recomendado para validar firmas.

Desde el chat:

- `mi numero de whatsapp es 926342398`
- `enviame la lista por whatsapp automatico`

## Configurar LG ThinQ con Personal Access Token (PAT)

El asistente incluye integración con LG ThinQ usando un Personal Access Token para acceso directo a dispositivos y estados.

**Variables requeridas en Render (Environment):**

- `LGTHINQ_API_BASE_URL` (ej: `https://api-aic.lgthinq.com`)
- `LGTHINQ_API_PAT` (tu Personal Access Token)

**Variables opcionales:**

- `LGTHINQ_DEFAULT_DEVICE_ID` (si tienes varios dispositivos, específica cuál usar por defecto)
- `LGTHINQ_WEBHOOK_SECRET` (para validar webhooks)

**Pasos:**

1. Obtén tu Personal Access Token (PAT) desde tu cuenta LG ThinQ
2. Configura las variables en Render:
   - `LGTHINQ_API_BASE_URL` = URL base de la API (ej: `https://api-aic.lgthinq.com`)
   -` LGTHINQ_API_PAT` = el token que obtuviste
3. Haz redeploy

**Comandos de ejemplo en el chat:**

- `lista mis dispositivos LG`
- `estado de mi lavadora LG`
- `estado de mi secadora LG`
- `avísame cuando termine la lavadora LG`
- `desactiva la alerta de la lavadora LG`
- `revisar alerta LG`

**Alertas automáticas:**

- Si tu proveedor soporta webhook, envía eventos a `POST /integrations/lgthinq/webhook`
- Si usas polling, llama a `POST /integrations/lgthinq/poll`
- El sistema detecta cambios de estado y registra eventos como `cycle_finished`
- Si WhatsApp está configurado, intentará avisarte automáticamente cuando detecte que terminó el ciclo

## Integrar Alexa sin cambiar la logica actual

La API incluye un webhook para Alexa que reutiliza exactamente el mismo motor de chat:

- `POST /alexa/webhook`

Produccion:

- `https://tu-app.onrender.com/alexa/webhook`

La Skill de Alexa solo envia texto al backend y el backend responde usando `ChatService.reply(...)`, por lo que se mantiene el mismo comportamiento que ya tienes en web/chat.

### 1) Crear Skill Custom en Alexa Developer Console

1. Crea una Skill tipo `Custom`.
2. En `Endpoint`, configura HTTPS apuntando a tu webhook.
3. Guarda y construye el modelo.

### 2) Interaction Model recomendado

Define un intent libre, por ejemplo `ComandoHogarIntent`, con slot:

- Slot name: `message`
- Slot type: `AMAZON.SearchQuery`

Utterances sugeridas:

- `{message}`
- `quiero {message}`
- `necesito {message}`

Con esto Alexa enviara frases completas como:

- `estado de mi lavadora LG`
- `inicia un ciclo delicado en la lavadora LG`
- `comprar 2 leche`

### 3) Intents nativos ya cubiertos

- `AMAZON.HelpIntent`
- `AMAZON.StopIntent`
- `AMAZON.CancelIntent`
- `AMAZON.FallbackIntent`

## Ejemplos de uso

### Crear producto

```json
POST /productos
{
  "name": "Yogurt",
  "category": "Lácteos",
  "unit": "unidad",
  "stock_current": 4,
  "stock_minimum": 2,
  "location": "Refrigerador",
  "expiration_date": "2026-03-25"
}
```

### Registrar compra

```json
POST /compras
{
  "product_name": "Yogurt",
  "quantity": 3,
  "unit_price": 1.8,
  "store": "Plaza Vea"
}
```

### Registrar consumo

```json
POST /consumos
{
  "product_name": "Yogurt",
  "quantity": 1,
  "note": "Desayuno"
}
```

### Guardar memoria

```json
POST /memoria
{
  "key": "marca favorita de leche",
  "value": "Gloria"
}
```

### Chat

```json
POST /chat
{
  "message": "también 3 de arroz",
  "conversation_id": "c1be5c70-7f29-48ce-8da5-fd9c4a873b92"
}
```

`conversation_id` es opcional en el primer mensaje. Reutiliza el valor que devuelve la respuesta para continuar; envía `DELETE /chat/{conversation_id}` para borrar ese historial.

También puedes usar:

- `comprar 2 Leche`
- `consumir 1 Leche`
- `ver inventario`
- `ver alertas`
- `recuerda bebida favorita: café`

## Próximas mejoras recomendadas

- Interfaz web propia.
- Reconocimiento de voz.
- Lector de tickets u OCR.
- Recomendador de recetas.
- Panel de consumo mensual.
- Login y usuarios múltiples.
- Integración con WhatsApp o Telegram.
