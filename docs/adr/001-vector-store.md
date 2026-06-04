# ADR 001: Selección de Vector Store

**Estado:** Aceptado  
**Fecha:** 2026-06-04

## Contexto

Necesitamos un vector store para almacenar embeddings de ~500K chunks de documentos y servir búsquedas semánticas con latencia < 100ms bajo carga concurrente. Las opciones evaluadas fueron:

- **pgvector**: extensión de PostgreSQL, reusa infraestructura existente
- **Qdrant**: vector store especializado, self-hosted
- **Pinecone**: servicio gestionado en la nube

## Decisión

Usamos **Qdrant self-hosted en Docker**.

## Justificación

| Criterio         | pgvector | Qdrant | Pinecone |
|------------------|----------|--------|----------|
| Costo            | $0       | $0     | $$$      |
| Filtrado metadata| Básico   | Nativo | Nativo   |
| Performance      | Medio    | Alto   | Alto     |
| Vendor lock-in   | No       | No     | Sí       |
| Operaciones      | Simple   | Medio  | Ninguna  |

Qdrant ofrece filtrado nativo por metadata (necesario para filtrar por tipo de documento o fuente), soporte gRPC para eficiencia, y sharding horizontal si escala. No hay costo por llamada y evitamos vendor lock-in.

pgvector se descartó porque agrega carga a la base de datos de negocio y su performance en búsquedas vectoriales es inferior a vectores especializados.

Pinecone se descartó por costo y porque introduce dependencia de un servicio externo crítico.

## Consecuencias

**Positivas:**
- Sin costo por consulta
- Filtros complejos por metadata sin overhead
- Escalamiento horizontal con sharding

**Negativas:**
- Requiere operar un servicio adicional en producción
- Si migramos a cloud gestionado, necesitamos pipeline de migración de datos
