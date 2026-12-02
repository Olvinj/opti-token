# OPTI-TOKEN — primera versión funcional

Aplicación web React + FastAPI para medir tokens, limpiar prompts de forma conservadora, llamar a un proveedor compatible con OpenAI, registrar costos y reutilizar respuestas exactas mediante caché TTL.

## Requisitos
- Python 3.11+
- Node.js 20+
- Una API key de un proveedor compatible con OpenAI para probar llamadas reales.

## Instalación local

### 1. Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env   # Windows
# En macOS/Linux: cp .env.example .env
```
Edita `backend/.env`: configura `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`, `APP_API_KEY` y los precios correspondientes al modelo/proveedor. No compartas el archivo `.env`.
```bash
uvicorn app.main:app --reload --port 8765
```
Documentación interactiva: http://localhost:8765/docs

### 2. Frontend (otra terminal)
```bash
cd frontend
npm install
npm run dev
```
Abre http://localhost:5173. Si definiste `APP_API_KEY`, introdúcela en Configuración del frontend.

## Docker
Crea `backend/.env` a partir de `.env.example` y luego:
```bash
docker compose up --build
```
Frontend: http://localhost:5173. API: http://localhost:8765.

## Publicación sencilla en Render
1. Sube el proyecto a GitHub.
2. Crea una cuenta gratuita en [Render](https://render.com).
3. Selecciona **New > Blueprint** y conecta el repositorio.
4. Render leerá `render.yaml` y creará el backend y el frontend.
5. Los dos servicios están configurados con el plan gratuito. En `opti-token-api`, añade tu `AI_API_KEY` para habilitar llamadas al proveedor.

Los servicios gratuitos pueden dormir cuando no se usan y el primer acceso puede tardar. El almacenamiento SQLite del backend es efímero en Render Free, por lo que su historial puede reiniciarse al reiniciar o volver a desplegar.

## Pruebas
```bash
cd backend
pip install pytest
pytest -q
```

## Qué funciona en esta entrega
- Conteo de tokens mediante `tiktoken` con el tokenizador correspondiente al modelo cuando está disponible (fallback `cl100k_base`).
- Optimizador conservador por reglas; devuelve comparación de tokens antes/después.
- Envío real a API estilo OpenAI, uso de tokens reportados por el proveedor y cálculo de costo según precios configurados.
- Caché TTL de coincidencia exacta normalizada, respetando modelo e instrucciones de sistema; opción para omitir caché si se requieren datos frescos.
- Persistencia local SQLite para facilitar instalación y auditoría; historial y dashboard calculados desde registros reales.
- Clave opcional de acceso a la API de la aplicación; la clave del proveedor permanece en backend.

## Límites conocidos y siguiente etapa
Esta es una V1 funcional, no una implementación completa de todos los módulos del pliego:
- PostgreSQL y Redis no están activados en esta V1; SQLite guarda datos y caché. Se puede migrar a PostgreSQL/Redis para despliegue multiusuario.
- La caché es exacta, no semántica. No se hacen coincidencias aproximadas peligrosas.
- El optimizador es determinista y conservador; no garantiza reducción en todos los idiomas/prompts. Si el texto no se puede acortar con seguridad, lo conserva.
- El resumidor generativo, embeddings semánticos, autenticación multiusuario/roles, presupuestos con bloqueo, alertas y enrutamiento automático por complejidad son etapas posteriores.
- Los costos son estimaciones basadas en los precios por millón configurados y tokens reportados por la API. Actualiza precios para cada modelo/proveedor y moneda. El costo de caché es cero en llamadas al proveedor, pero la respuesta reutilizada sigue teniendo un costo computacional local.
- El ahorro comparativo de optimización estima la diferencia de tokens de entrada, manteniendo igual salida; no es una factura contrafactual del proveedor.

## Seguridad para producción
Usa HTTPS, secretos gestionados fuera del repositorio, autenticación robusta por usuario, límites de tasa, rotación de claves, cifrado de datos, políticas de retención y PostgreSQL/Redis gestionados. No expongas el backend directamente sin controles.
