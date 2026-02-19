# DSS Validation Server

Server REST per la validazione di documenti firmati (PAdES, CAdES, XAdES, ecc.) con generazione di report in PDF.

## Requisiti

- Java 17+
- Maven 3.6+

## API esposte

### API wrapper per client Python

| Metodo | Endpoint | Descrizione | Response |
|--------|----------|-------------|----------|
| POST | `/api/validate` | Valida il documento e restituisce il report PDF richiesto | JSON con `reportPdf` (Base64) |

**Request**: `application/json` con:
- `file` (obbligatorio): documento firmato in Base64 (PAdES, CAdES, XAdES, …)
- `validationDate` (opzionale): data in UTC ISO 8601, es. `2013-07-02T06:03:10Z`
- `reportType` (opzionale): `"simple"` oppure `"advanced"` (default: `"simple"`)
- `filename` (opzionale): nome file per DSS (default: `"signed-document"`)

**Response**: `application/json`:
```json
{
  "reportPdf": "<base64>"
}
```

Esempio curl:
```bash
# Report simple (default)
BASE64_FILE=$(base64 -w0 documento-firmato.pdf)
curl -X POST http://localhost:8080/api/validate \
  -H "Content-Type: application/json" \
  -d "{\"file\":\"$BASE64_FILE\",\"reportType\":\"simple\",\"validationDate\":\"2013-07-02T06:03:10Z\"}" \
  --output report.json

# Report advanced
curl -X POST http://localhost:8080/api/validate \
  -H "Content-Type: application/json" \
  -d "{\"file\":\"$BASE64_FILE\",\"reportType\":\"advanced\"}" \
  --output report.json
```

### API REST standard (JSON DTO)

| Metodo | Endpoint | Descrizione | Response |
|--------|----------|-------------|----------|
| POST | `/rest/validation/validateSignature` | Valida il documento firmato | JSON con SimpleReport, DetailedReport (XML embedded) |
| POST | `/rest/validation/getOriginalDocuments` | Estrae i documenti originali (firma detached) | JSON con lista RemoteDocument |

Per ottenere i report in PDF usare l'endpoint `/api/validate` (request/response JSON con Base64).

## Request (API REST standard)

Tutte le API REST accettano `DataToValidateDTO` (JSON) con:
- `signedDocument`: `RemoteDocument` (bytes: Base64, name: nome file)
- `originalDocuments`: opzionale, per firme detached
- `policy`: opzionale, politica di validazione
- `validationTime`: opzionale, data di validazione

## Build e avvio

```bash
# Build
mvn clean package -pl dss-validation-server -am -DskipTests

# Avvio
java -jar dss-validation-server/target/dss-validation-server-6.4.RC1.jar
```

Oppure da IDE: eseguire `DssValidationServerApplication`.

Server in ascolto su **http://localhost:8080** (configurabile in `application.properties`).

## Esempi di chiamata

**API wrapper (per client Python):**
```bash
BASE64_FILE=$(base64 -w0 documento-firmato.pdf)
curl -X POST http://localhost:8080/api/validate \
  -H "Content-Type: application/json" \
  -d "{\"file\":\"$BASE64_FILE\",\"reportType\":\"simple\",\"validationDate\":\"2013-07-02T06:03:10Z\"}" \
  --output report.json
```

**API REST standard (validazione, risposta JSON):**
```bash
curl -X POST http://localhost:8080/rest/validation/validateSignature \
  -H "Content-Type: application/json" \
  -d '{"signedDocument":{"bytes":"<base64-del-pdf-firmato>","name":"documento.pdf"}}' \
  --output reports.json
```
