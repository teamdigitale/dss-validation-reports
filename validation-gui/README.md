# DSS Validation GUI

GUI multipiattaforma per la validazione batch delle firme digitali tramite DSS Validation Server.

## Caratteristiche

- **Multipiattaforma**: Windows, Linux, macOS
- **Health Check**: Verifica che il server DSS sia disponibile (non avvia/ferma il server)
- **Input**: URL server DSS, Directory origine/destinazione, data, filtering directory, intervallo tra le richieste, formato report, pattern nome file report

## Requisiti

- Python 3.12+
- DSS Validation Server già avviato e accessibile

## Configurazione

Il server DSS deve essere già in esecuzione e accessibile all'URL configurato (default: `http://localhost:8080`).

## Utilizzo

Dopo aver installato i requirements.txt nel Virtual Env, eseguire:

```bash
python digital_signature_validator_gui.py
```

## Componenti

- `digital_signature_validation_gui.py`: GUI principale
- `dss_batch_verifier.py`: Client per il server DSS
- `digital_signature_utils.py`: Utility comuni per firme digitali
- `xls_report_generator.py`: Generazione report XLSX/CSV
- nella directory test casi di test per estrazione date e logica smart retry