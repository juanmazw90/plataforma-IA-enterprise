# ADR 003: Estrategia de Doble Barrera para Guardrails

**Estado:** Aceptado  
**Fecha:** 2026-06-04

## Contexto

Los documentos empresariales pueden contener PII (emails, DNI, teléfonos). Si este contenido llega al vector store y luego al LLM, puede ser expuesto en las respuestas. Las alternativas evaluadas fueron:

- **Solo guardrail en output**: filtrar PII únicamente en la respuesta final
- **Solo guardrail en ingesta**: sanitizar documentos al indexar
- **Doble barrera**: guardrails en ingesta Y en la respuesta generada

## Decisión

Implementamos **doble barrera**: guardrails activos en la ingesta de documentos y en cada respuesta generada.

## Justificación

Un guardrail únicamente en output no previene que datos sensibles contaminen el vector store. Si el contexto recuperado contiene PII, el LLM puede incluirla en su respuesta aunque luego la filtremos, y además queda almacenada en Qdrant donde podría recuperarse en otros contextos.

Un guardrail únicamente en ingesta no protege contra PII introducida por el usuario en sus queries (e.g., "Mi email es X, ¿qué debo hacer?"), ni contra PII que el LLM sintetice cruzando múltiples fragmentos.

La doble barrera garantiza que:
1. El vector store almacena datos ya sanitizados
2. Las respuestas nunca exponen PII aunque algo pase por la primera barrera

## Consecuencias

**Positivas:**
- Vector store limpio: la PII no persiste en los embeddings
- Protección en profundidad: dos oportunidades de detección
- Cumplimiento simplificado (GDPR, CCPA): los datos sensibles se redactan antes de almacenarse

**Negativas:**
- Latencia adicional: ~5-10ms por request (dos pasadas de regex + NER si se agrega)
- Falsos positivos posibles (e.g., un número de teléfono detectado en contexto que no es PII)
- Mayor complejidad en el pipeline de ingesta
