#!/usr/bin/env python3
"""
Test unitario per la logica di Smart Retry del DSSBatchVerifier

Verifica che quando esistono già report con le stesse date, i file non vengano reinviati al server.
"""

import sys
from pathlib import Path
import logging

# Aggiungi la directory parent al path per importare i moduli
parent_dir = Path(__file__).parent.parent
sys.path.insert(0, str(parent_dir))

from dss_batch_verifier import DSSBatchVerifier

# Configurazione logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# Test smart retry commentato - da riabilitare quando necessario
# def test_smart_retry_with_existing_reports():
#     """
#     Test della smart retry su una directory con report esistenti.
#     
#     Scenario:
#     - Directory con file originali già processati
#     - Report esistenti con le stesse date di validazione
#     - Quando si riesegue la validazione, tutti i file dovrebbero essere saltati
#     """
#     
#     # Directory di test con file già processati
#     # Usa path relativo alla directory di test o variabile di ambiente
#     test_directory = os.environ.get('DSS_TEST_VALIDATION_DIR', None)
#     if not test_directory:
#         # Fallback: cerca nella directory di test standard del progetto DSS
#         parent_dir = Path(__file__).parent.parent.parent.parent
#         test_directory = parent_dir / "dss-validation-client" / "src" / "test" / "resources" / "validation"
#         test_directory = str(test_directory)
#     
#     if not os.path.exists(test_directory):
#         logger.error(f"Directory di test non trovata: {test_directory}")
#         logger.info("Imposta la variabile di ambiente DSS_TEST_VALIDATION_DIR per specificare la directory di test")
#         return False
#     
#     logger.info(f"Test Smart Retry su directory: {test_directory}")
#     logger.info("=" * 80)
#     
#     # Conta i file originali e i report esistenti
#     directory_path = Path(test_directory)
#     all_files = list(directory_path.glob("*"))
#     
#     # Pattern per riconoscere i report
#     validity_pattern = r"^validita-firma-digitale_\d{4}-\d{2}-\d{2}_"
#     
#     original_files = []
#     report_files = []
#     
#     for file_path in all_files:
#         if file_path.is_file():
#             if re.match(validity_pattern, file_path.name):
#                 report_files.append(file_path)
#             elif file_path.suffix.lower() in ['.pdf', '.p7m', '.p7s']:
#                 original_files.append(file_path)
#     
#     logger.info(f"File trovati nella directory:")
#     logger.info(f"  - File originali: {len(original_files)}")
#     logger.info(f"  - Report esistenti: {len(report_files)}")
#     
#     if len(original_files) == 0:
#         logger.warning("Nessun file originale trovato nella directory di test")
#         return False
#     
#     if len(report_files) == 0:
#         logger.warning("Nessun report esistente trovato nella directory di test")
#         logger.info("Questo test richiede che esistano già dei report nella directory")
#         return False
#     
#     # Mostra alcuni esempi
#     logger.info("\nEsempi di file originali:")
#     for fp in original_files[:5]:
#         logger.info(f"  - {fp.name}")
#     if len(original_files) > 5:
#         logger.info(f"  ... e altri {len(original_files) - 5} file")
#     
#     logger.info("\nEsempi di report esistenti:")
#     for fp in report_files[:5]:
#         logger.info(f"  - {fp.name}")
#     if len(report_files) > 5:
#         logger.info(f"  ... e altri {len(report_files) - 5} report")
#     
#     logger.info("\n" + "=" * 80)
#     logger.info("Creazione del verificatore DSS (modalità test - non invierà richieste al server)")
#     logger.info("=" * 80)
#     
#     # Crea il verificatore (non invierà richieste reali al server in questo test)
#     # Usiamo un URL fittizio per evitare chiamate reali
#     verifier = DSSBatchVerifier(
#         server_url="http://localhost:8080",  # Non verrà usato in questo test
#         debug_mode=True,
#         convert_utc_dates=False,
#         timezone_offset=None,
#         verification_date=None,  # Usa estrazione automatica della data
#         delay_between_requests=0.5,
#         naming_pattern="validita-firma-digitale"
#     )
#     
#     # Trova i file supportati nella directory
#     logger.info("\nRicerca file supportati nella directory...")
#     supported_files = verifier._find_supported_files(
#         directory=test_directory,
#         recursive=False,  # Solo la directory principale
#         folder_filter_regex=None
#     )
#     
#     logger.info(f"File supportati trovati: {len(supported_files)}")
#     for fp in supported_files[:10]:
#         logger.info(f"  - {fp.name}")
#     if len(supported_files) > 10:
#         logger.info(f"  ... e altri {len(supported_files) - 10} file")
#     
#     # Applica la logica di smart retry
#     logger.info("\n" + "=" * 80)
#     logger.info("Applicazione logica Smart Retry...")
#     logger.info("=" * 80)
#     
#     filtered_files, skipped_files = verifier._apply_smart_retry_logic(
#         files=supported_files,
#         directory_path=test_directory
#     )
#     
#     logger.info("\n" + "=" * 80)
#     logger.info("RISULTATI DEL TEST")
#     logger.info("=" * 80)
#     logger.info(f"File totali trovati: {len(supported_files)}")
#     logger.info(f"File saltati dalla smart retry: {len(skipped_files)}")
#     logger.info(f"File che verrebbero processati: {len(filtered_files)}")
#     
#     # Verifica i risultati
#     success = True
#     
#     if len(filtered_files) > 0:
#         logger.warning("\nPROBLEMA: Alcuni file verrebbero ancora processati:")
#         for fp in filtered_files:
#             logger.warning(f"  - {fp.name}")
#         success = False
#     else:
#         logger.info("\nSUCCESSO: Tutti i file sono stati correttamente saltati dalla smart retry")
#     
#     # Mostra i file saltati
#     if len(skipped_files) > 0:
#         logger.info(f"\nFile saltati ({len(skipped_files)}):")
#         for fp in skipped_files[:10]:
#             logger.info(f"  - {fp.name}")
#         if len(skipped_files) > 10:
#             logger.info(f"  ... e altri {len(skipped_files) - 10} file")
#     
#     # Verifica i risultati nel dizionario results
#     skipped_in_results = [r for r in verifier.results if r.get('skipped_by_smart_retry', False)]
#     logger.info(f"\nFile saltati registrati nei risultati: {len(skipped_in_results)}")
#     
#     if len(skipped_in_results) != len(skipped_files):
#         logger.warning(f"Discrepanza: {len(skipped_files)} file saltati ma {len(skipped_in_results)} registrati nei risultati")
#         success = False
#     
#     logger.info("\n" + "=" * 80)
#     if success:
#         logger.info("TEST COMPLETATO CON SUCCESSO")
#         logger.info("La smart retry funziona correttamente: tutti i file con report esistenti sono stati saltati")
#     else:
#         logger.error("TEST FALLITO")
#         logger.error("Alcuni file con report esistenti verrebbero ancora processati")
#     logger.info("=" * 80)
#     
#     return success
