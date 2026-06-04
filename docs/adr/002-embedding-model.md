# ADR 002: Selección de Modelo de Embeddings

**Estado:** Aceptado  
**Fecha:** 2026-06-04

## Contexto

El modelo de embeddings es crítico para la calidad de recuperación del RAG. Las opciones evaluadas fueron:

- **sentence-transformers/all-MiniLM-L6-v2**: modelo local, 384 dimensiones
- **OpenAI text-embedding-ada-002**: API externa, 1536 dimensiones
- **Cohere embed-multilingual-v3**: API externa, multilingüe

## Decisión

Usamos **`sentence-transformers/all-MiniLM-L6-v2`** ejecutado localmente.

## Justificación

| Criterio             | all-MiniLM-L6-v2 | ada-002  | Cohere   |
|----------------------|------------------|----------|----------|
| Costo por 1M tokens  | $0               | $0.10    | $0.10    |
| Latencia             | ~5ms (local)     | ~80ms    | ~80ms    |
| Dimensiones          | 384              | 1536     | 1024     |
| Disponibilidad       | 100%             | Depende API | Depende API |
| Calidad              | Buena            | Muy buena | Muy buena |

Para un volumen alto de documentos y queries, el costo de APIs externas escala linealmente. A 1M tokens diarios, ada-002 costaría ~$100/mes. El modelo local es predecible en latencia, no tiene dependencias de red en el hot path, y su calidad es suficiente para documentos técnicos en inglés/español.

La reducción de calidad respecto a ada-002 (~5-10% en benchmarks) es aceptable dado el ahorro de costo y la ganancia en latencia.

## Consecuencias

**Positivas:**
- Costo cero de embeddings, independientemente del volumen
- Latencia predecible (sin variabilidad de red)
- Sin dependencia de disponibilidad de API externa

**Negativas:**
- Menor calidad de recuperación que ada-002 para queries muy complejas
- Requiere GPU (o suficiente CPU) en el servidor de la API
- Modelo en inglés; calidad reducida para documentos en español con terminología técnica
