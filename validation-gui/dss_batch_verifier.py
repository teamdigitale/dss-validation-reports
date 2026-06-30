#!/usr/bin/env python3
"""
DSS Batch Verifier

Client Python per il DSS Validation Server che espone gli stessi parametri di PosteBatchVerifier.
Supporta validazione batch di documenti PAdES e CAdES tramite server DSS.

Autore: Raffaele P.
Versione: 1.0
"""

import base64
import datetime
import json
import logging
import shutil
import sys
import time
from pathlib import Path
from typing import List, Dict, Any, Optional
from urllib.parse import urljoin

import requests

# Import per la conversione UTC
try:
    from utc_date_converter import UTCDateConverter
    UTC_CONVERTER_AVAILABLE = True
except ImportError:
    UTC_CONVERTER_AVAILABLE = False

# Configurazione logging globale
logger = logging.getLogger(__name__)

# Import utility comuni
try:
    import importlib
    import digital_signature_utils
    # Forza il reload del modulo per evitare problemi di caching
    importlib.reload(digital_signature_utils)
    # COMMENTATO: has_digital_signature non viene più usata - il server DSS è l'autorità finale
    # from digital_signature_utils import has_digital_signature
    from digital_signature_utils import extract_signature_date, SignatureDateExtractor
    DIGITAL_SIGNATURE_UTILS_AVAILABLE = True
except ImportError:
    DIGITAL_SIGNATURE_UTILS_AVAILABLE = False
    extract_signature_date = None
    SignatureDateExtractor = None

# Import per generazione report XLS
try:
    from xls_report_generator import generate_xls_report
    XLS_REPORT_AVAILABLE = True
except ImportError:
    XLS_REPORT_AVAILABLE = False
    logger.warning("xls_report_generator non disponibile, report XLS non sarà generato")


class DSSBatchVerifier:
    """Classe per la verifica batch delle firme digitali tramite DSS Validation Server"""
    
    def __init__(self, server_url: str = "http://localhost:8080", debug_mode: bool = False, 
                 convert_utc_dates: bool = False, timezone_offset: int = None, 
                 verification_date: Optional[datetime.datetime] = None,
                 delay_between_requests: float = 1.0, naming_pattern: str = "validita-firma-digitale",
                 auth: Optional[Any] = None):
        """
        Inizializza il verificatore batch DSS
        
        Args:
            server_url: URL del server DSS di validazione
            debug_mode: Se creare file debug (solo per modalità sviluppo)
            convert_utc_dates: Se convertire le date UTC nei report PDF
            timezone_offset: Offset timezone in ore per la conversione (None = rilevamento automatico dal client)
            verification_date: Data di verifica per la validità delle firme (None = data corrente)
            delay_between_requests: Delay tra le richieste al server in secondi
            naming_pattern: Pattern per il naming dei file di output
            auth: Autenticazione HTTP (es. requests.auth.HTTPBasicAuth) per server che richiedono Basic Auth
        """
        self.server_url = server_url.rstrip('/')
        self.auth = auth
        self.debug_mode = debug_mode
        self.convert_utc_dates = convert_utc_dates
        self.verification_date = verification_date
        self.delay_between_requests = delay_between_requests
        self.naming_pattern = naming_pattern
        self.report_type = "SIMPLE"  # Tipo di report di default
        
        # Rileva automaticamente il timezone dal client locale se non specificato
        if timezone_offset is None:
            import datetime
            local_now = datetime.datetime.now()
            utc_now = datetime.datetime.utcnow()
            self.timezone_offset = int((local_now - utc_now).total_seconds() / 3600)
            logger.info(f"Timezone rilevato automaticamente: +{self.timezone_offset} ore")
        else:
            self.timezone_offset = timezone_offset
            logger.info(f"Timezone impostato manualmente: +{self.timezone_offset} ore")
        
        # Log della data di verifica
        if self.verification_date:
            logger.info(f"Data di verifica impostata: {self.verification_date.strftime('%Y-%m-%d %H:%M:%S')}")
        else:
            logger.info("Data di verifica: data corrente")
        
        self.results = []
        
        # Cartella temporanea per i file durante il processo
        self.temp_output_dir = Path("temp_output")
        
        # Se la cartella temporanea esiste già, rinominala per mantenere lo storico
        if self.temp_output_dir.exists():
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_dir = Path(f"temp_output_{timestamp}")
            self.temp_output_dir.rename(backup_dir)
            logger.info(f"Cartella temporanea esistente rinominata in: {backup_dir}")
        
        # Crea una nuova cartella temporanea pulita
        self.temp_output_dir.mkdir(exist_ok=True)
        logger.info(f"Nuova cartella temporanea creata: {self.temp_output_dir}")
        
        # Directory base di input per mantenere la struttura
        self.input_base_dir = None
        
        # Verifica disponibilità librerie
        self._check_dependencies()
    
    def _check_dependencies(self):
        """Verifica che tutte le dipendenze necessarie siano disponibili"""
        missing_deps = []
        
        try:
            import requests
        except ImportError:
            missing_deps.append("requests")
        
        if missing_deps:
            logger.warning(f"Librerie mancanti: {', '.join(missing_deps)}")
            logger.warning("Alcune funzionalità potrebbero non essere disponibili")
        else:
            logger.info("Tutte le librerie necessarie sono disponibili")
    
    def set_input_base_dir(self, base_dir: str):
        """Imposta la directory base di input per mantenere la struttura delle cartelle"""
        self.input_base_dir = Path(base_dir)
        logger.info(f"Directory base di input impostata: {self.input_base_dir}")
    
    def verify_batch_with_auto_date(self, input_dir: str, download_dir: str, 
                                  recursive: bool = True, smart_retry: bool = False) -> List[Dict[str, Any]]:
        """
        Verifica batch con data automatica (compatibile con PosteCertBatchVerifier)
        
        Args:
            input_dir: Directory contenente i file da verificare
            download_dir: Directory dove salvare i report di validità
            recursive: Se cercare file ricorsivamente nelle sottocartelle
            smart_retry: Se applicare logica di retry intelligente
            
        Returns:
            Lista dei risultati della verifica
        """
        return self.verify_directory(input_dir, download_dir, recursive=recursive, smart_retry=smart_retry)
    
    def verify_directory(self, input_dir: str, download_dir: str, 
                        recursive: bool = True, smart_retry: bool = False,
                        folder_filter_regex: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Verifica tutti i file in una directory
        
        Args:
            input_dir: Directory contenente i file da verificare
            download_dir: Directory dove salvare i report di validità
            recursive: Se cercare file ricorsivamente nelle sottocartelle
            smart_retry: Se applicare logica di retry intelligente
            folder_filter_regex: Regex per filtrare le cartelle (opzionale)
        
        Returns:
            Lista dei risultati della verifica
        """
        logger.info(f"Inizio verifica directory: {input_dir}")
        logger.info(f"Directory output: {download_dir}")
        logger.info(f"Ricorsivo: {recursive}")
        logger.info(f"Smart retry: {smart_retry}")
        logger.info(f"Server DSS: {self.server_url}")
        if folder_filter_regex:
            logger.info(f"Filtraggio cartelle: {folder_filter_regex}")
        
        # Imposta la directory base di input
        self.set_input_base_dir(input_dir)
        # Salva download_dir per uso in _create_validation_report
        self._download_dir = download_dir
        
        try:
            # Trova tutti i file supportati
            files = self._find_supported_files(input_dir, recursive, folder_filter_regex)
            
            if not files:
                logger.warning("Nessun file supportato trovato")
                return []
            
            # Log del numero totale di file trovati (prima di smart_retry)
            total_files_found = len(files)
            logger.info(f"Trovati {total_files_found} file supportati nella directory")
            skipped_by_smart_retry = 0
            
            # Applica smart retry se richiesto
            skipped_by_smart_retry_files = []
            # Confronta i path normalizzati (assoluti) invece delle stringhe
            # per gestire correttamente path relativi vs assoluti della stessa directory
            input_dir_resolved = Path(input_dir).resolve()
            download_dir_resolved = Path(download_dir).resolve()
            if smart_retry and input_dir_resolved == download_dir_resolved:
                files_before_retry = len(files)
                files, skipped_by_smart_retry_files = self._apply_smart_retry_logic(files, input_dir)
                skipped_by_smart_retry = files_before_retry - len(files)
                if skipped_by_smart_retry > 0:
                    logger.info(f"Smart retry: {skipped_by_smart_retry} file saltati (già processati), {len(files)} file da processare")
                
                # COMMENTATO: Il client non deve verificare se un file ha firma digitale
                # Il server DSS è l'autorità finale per determinare se un file è firmato o meno
                # Tutti i file devono essere inviati al server per la verifica
                # 
                # # Controlla i file saltati da smart_retry per vedere se sono firmati digitalmente
                # # Se non sono firmati, aggiungili comunque ai risultati (se non già aggiunti)
                # for skipped_file in skipped_by_smart_retry_files:
                #     # Verifica se è già stato aggiunto ai risultati (dal metodo smart_retry)
                #     already_added = any(r.get('file_path') == str(skipped_file) for r in self.results)
                #     if not already_added:
                #         # Se non è stato aggiunto, verifica se è firmato
                #         if not has_digital_signature(skipped_file):
                #             logger.warning(f"File saltato da smart_retry ma NON firmato digitalmente: {skipped_file.name}")
                #             self.results.append({
                #                 'file_path': str(skipped_file),
                #                 'verification_date': None,
                #                 'success': False,
                #                 'error': 'File non firmato digitalmente',
                #                 'validation_status': 'File non firmato',
                #                 'validation_details': 'Il file non contiene firme digitali (saltato da smart_retry)',
                #                 'skipped_by_smart_retry': True,
                #                 'timestamp': datetime.datetime.now().isoformat()
                #             })
                
                if not files and not skipped_by_smart_retry_files:
                    logger.info("Smart retry: tutti i file sono già stati processati")
                    return self.results if self.results else []
            
            logger.info(f"File da processare: {len(files)}")
            
            # Contatori per statistiche
            skipped_not_signed = 0
            processed_count = 0
            success_count = 0
            failed_count = 0
            
            # Verifica ogni file
            for i, file_path in enumerate(files, 1):
                logger.info(f"Verifica file {i}/{len(files)}: {file_path.name} (percorso: {file_path})")
                try:
                    # COMMENTATO: Il client non deve verificare se un file ha firma digitale
                    # Il server DSS è l'autorità finale per determinare se un file è firmato o meno
                    # Tutti i file vengono inviati al server per la verifica
                    # 
                    # # Controlla se il file ha una firma digitale (solo per logging, ma invia comunque al server)
                    # logger.debug(f"Controllo firma digitale per {file_path.name}...")
                    # has_signature = has_digital_signature(file_path)
                    # logger.debug(f"Risultato controllo firma digitale per {file_path.name}: {has_signature}")
                    # 
                    # if not has_signature:
                    #     # Anche se il file non sembra avere una firma digitale, lo inviamo comunque al server
                    #     # Il server è l'autorità finale per determinare se il file è firmato o meno
                    #     logger.info(f"File senza firma digitale rilevata localmente: {file_path.name} - invio comunque al server per verifica")
                    
                    processed_count += 1
                    result = self._verify_single_file(file_path)
                    self.results.append(result)
                    
                    # Aggiorna il contatore se il server conferma che il file non è firmato
                    if not result.get('success', False):
                        if result.get('error', '') == 'File non firmato digitalmente' or result.get('validation_status') == 'File non firmato':
                            skipped_not_signed += 1
                    
                    if result['success']:
                        success_count += 1
                        logger.info(f"Verifica completata con successo: {file_path.name}")
                    else:
                        failed_count += 1
                        logger.warning(f"Verifica fallita: {file_path.name} - {result.get('error', 'Errore sconosciuto')}")
                    
                    # Delay tra le richieste
                    if i < len(files):
                        time.sleep(self.delay_between_requests)
                        
                except Exception as e:
                    failed_count += 1
                    logger.error(f"Errore durante la verifica di {file_path.name}: {e}")
                    self.results.append({
                        'file_path': str(file_path),
                        'verification_date': None,
                        'success': False,
                        'error': str(e),
                        'timestamp': datetime.datetime.now().isoformat()
                    })
            
            # Sposta i file dalla cartella temporanea alla directory finale
            moved_files = self._move_temp_files_to_final_dir(download_dir)
            
            # Conta i report generati dai file processati con successo
            reports_generated = sum(1 for r in self.results if r.get('success', False) and r.get('downloaded_file'))
            
            # Conta le firme effettivamente valide (overall_valid = True)
            valid_signatures_count = sum(1 for r in self.results if r.get('success', False) and 
                                        r.get('validation_status') == 'Firma valida')
            invalid_signatures_count = sum(1 for r in self.results if r.get('success', False) and 
                                          r.get('validation_status') == 'Firma non valida')
            
            # Conta i file non firmati (inclusi quelli processati dal server che hanno total_signatures = 0)
            files_not_signed_count = sum(1 for r in self.results if 
                                        (r.get('validation_status') == 'File non firmato' or 
                                         r.get('error', '') == 'File non firmato digitalmente'))
            
            # Log riepilogativo finale (solo se ci sono file da spostare o risultati)
            if moved_files or len(self.results) > 0:
                logger.info("=" * 60)
                logger.info(f"Riepilogo elaborazione:")
                logger.info(f"   File trovati inizialmente: {total_files_found}")
                if skipped_by_smart_retry > 0:
                    logger.info(f"   File saltati (smart retry - già processati): {skipped_by_smart_retry}")
                logger.info(f"   File da processare: {len(files)}")
                logger.info(f"   File effettivamente processati: {processed_count}")
                # Mostra il conteggio totale dei file non firmati (sia pre-check che confermati dal server)
                total_not_signed = skipped_not_signed + files_not_signed_count
                if total_not_signed > 0:
                    logger.info(f"   File non firmati: {total_not_signed}")
                    if skipped_not_signed > 0 and files_not_signed_count > 0:
                        logger.info(f"     - Saltati (pre-check): {skipped_not_signed}")
                        logger.info(f"     - Confermati dal server: {files_not_signed_count}")
                logger.info(f"   Verifiche riuscite (server ha risposto): {success_count}")
                logger.info(f"   Verifiche fallite (errore server/comunicazione): {failed_count}")
                logger.info(f"   Firme VALIDE (overall_valid=True): {valid_signatures_count}")
                logger.info(f"   Firme NON VALIDE (overall_valid=False): {invalid_signatures_count}")
                logger.info(f"   Totale risultati: {len(self.results)}")
                if reports_generated > 0:
                    logger.info(f"   Report generati: {reports_generated}")
                if moved_files:
                    logger.info(f"   Report spostati nella directory finale: {len(moved_files)}")
                    if reports_generated != len(moved_files):
                        logger.warning(f"   Discrepanza: {reports_generated} report generati ma {len(moved_files)} spostati")
                
                # Genera report XLS se disponibile
                if XLS_REPORT_AVAILABLE and len(self.results) > 0:
                    try:
                        xls_report_path = generate_xls_report(self.results, download_dir)
                        logger.info(f"   Report XLS generato: {xls_report_path}")
                    except Exception as e:
                        logger.warning(f"   Errore nella generazione del report XLS: {e}")
                
                logger.info("=" * 60)
            
            return self.results
            
        except Exception as e:
            logger.error(f"Errore durante la verifica della directory: {e}")
            return []
        finally:
            # Reset della directory base
            self.input_base_dir = None
    
    def _find_supported_files(self, directory: str, recursive: bool = True, folder_filter_regex: Optional[str] = None) -> List[Path]:
        """Trova tutti i file supportati nella directory con filtraggio cartelle opzionale"""
        directory_path = Path(directory)
        supported_extensions = ['.pdf', '.p7m', '.p7s']
        
        files = []
        
        if folder_filter_regex:
            # Filtraggio cartelle abilitato
            try:
                import re
                folder_pattern = re.compile(folder_filter_regex)
                logger.info(f"Filtraggio cartelle con regex: {folder_filter_regex}")
                
                if recursive:
                    # Naviga ricorsivamente ma filtra le cartelle
                    # IMPORTANTE: Non scartare la cartella parent se non matcha, ma continua a navigare
                    # nelle sottocartelle per cercare cartelle che matchano
                    import os
                    for root, dirs, files_in_dir in os.walk(directory_path):
                        root_path = Path(root)
                        current_dir_name = root_path.name
                        
                        # Controlla se la cartella corrente matcha la regex
                        # Usa search invece di match per permettere pattern più flessibili
                        dir_matches = folder_pattern.search(current_dir_name) is not None
                        
                        if dir_matches:
                            # Cartella matchata - processa i file in questa cartella
                            logger.debug(f"Cartella inclusa (match regex): {current_dir_name}")
                            for file in files_in_dir:
                                file_path = root_path / file
                                if file_path.suffix.lower() in supported_extensions:
                                    files.append(file_path)
                        else:
                            # Cartella non matchata - NON processare i file qui
                            # ma continua a navigare nelle sottocartelle
                            logger.debug(f"Cartella esclusa (non match regex): {current_dir_name} - continuo a navigare sottocartelle")
                        
                        # NON filtrare le sottocartelle - continua a navigare tutte le sottocartelle
                        # indipendentemente dal fatto che matchino o meno (così possiamo trovare
                        # cartelle che matchano in profondità)
                        # dirs rimane invariato per navigare tutte le sottocartelle
                else:
                    # Non ricorsivo - controlla solo la cartella root
                    root_name = directory_path.name
                    # Usa search invece di match per permettere pattern più flessibili
                    if folder_pattern.search(root_name):
                        logger.debug(f"Cartella root inclusa (match regex): {root_name}")
                        for ext in supported_extensions:
                            files.extend(directory_path.glob(f"*{ext}"))
                    else:
                        logger.debug(f"Cartella root esclusa (non match regex): {root_name}")
                        
            except re.error as e:
                logger.error(f"Errore nella regex: {e}")
                logger.info("Disabilito il filtraggio cartelle")
                # Fallback alla ricerca normale
                if recursive:
                    for ext in supported_extensions:
                        files.extend(directory_path.glob(f"**/*{ext}"))
                else:
                    for ext in supported_extensions:
                        files.extend(directory_path.glob(f"*{ext}"))
        else:
            # Nessun filtraggio cartelle
            if recursive:
                for ext in supported_extensions:
                    files.extend(directory_path.glob(f"**/*{ext}"))
            else:
                for ext in supported_extensions:
                    files.extend(directory_path.glob(f"*{ext}"))
        
        # Filtra solo i file (non le directory) e deduplica per percorso assoluto
        unique_files = {}
        for f in files:
            if f.is_file():
                # Usa il percorso assoluto come chiave per evitare duplicati
                abs_path = f.resolve()
                if abs_path not in unique_files:
                    unique_files[abs_path] = f
        
        # RIMOSSO: Logica di filtraggio priorità prima di inviare al server
        # Ora inviamo TUTTI i file al server DSS, che è l'autorità finale
        # La priorità viene applicata solo nella smart retry quando esiste già un report
        
        # Restituisci tutti i file trovati senza filtraggio
        return list(unique_files.values())
    
    def _apply_smart_retry_logic(self, files: List[Path], directory_path: str) -> tuple[List[Path], List[Path]]:
        """
        Applica logica di retry intelligente per escludere file già processati.
        Salta i FILE ORIGINALI se esiste già un report per quel file con la stessa data di validazione.
        
        Returns:
            tuple: (file_da_processare, file_saltati_da_smart_retry)
        """
        try:
            from pathlib import Path
            import re
            
            directory = Path(directory_path)
            filtered_files = []
            skipped_files = []  # File saltati da smart_retry (per controllo successivo)
            excluded_count = 0
            excluded_original_files = []  # File originali saltati
            excluded_report_files = []     # File di report saltati
            
            # Pattern per riconoscere file di validità (report)
            validity_pattern = r"^validita-firma-digitale_\d{4}-\d{2}-\d{2}_"
            
            logger.info("Applicando logica di retry intelligente...")
            logger.info("   Verificando quali file hanno già un report esistente...")
            
            # Helper function per ottenere il nome base (senza tutte le estensioni note)
            def get_base_name(file_path: Path) -> str:
                """Ottiene il nome base del file rimuovendo TUTTE le estensioni note (.pdf, .p7m, .p7s)"""
                file_name = file_path.name
                known_extensions = ['.pdf', '.p7m', '.p7s']
                base_name = file_name
                while True:
                    removed = False
                    for ext in known_extensions:
                        if base_name.lower().endswith(ext):
                            base_name = base_name[:-len(ext)]
                            removed = True
                            break
                    if not removed:
                        break
                return base_name
            
            # Helper function per contare le estensioni note nel nome del file
            def count_extensions(file_path: Path) -> int:
                """Conta quante estensioni note (.pdf, .p7m, .p7s) ha il file"""
                file_name = file_path.name
                known_extensions = ['.pdf', '.p7m', '.p7s']
                count = 0
                temp_name = file_name.lower()
                while True:
                    found = False
                    for ext in known_extensions:
                        if temp_name.endswith(ext):
                            temp_name = temp_name[:-len(ext)]
                            count += 1
                            found = True
                            break
                    if not found:
                        break
                return count
            
            # Raggruppa i file per nome base e directory
            files_by_base = {}
            for file_path in files:
                # Salta i file di report nella fase di raggruppamento
                if re.match(validity_pattern, file_path.name):
                    continue
                
                directory = file_path.parent
                base_name = get_base_name(file_path)
                key = (directory, base_name)
                
                if key not in files_by_base:
                    files_by_base[key] = []
                files_by_base[key].append(file_path)
            
            # Per ogni gruppo con più file, verifica se esiste già un report e applica priorità
            files_to_skip = set()
            for (directory, base_name), file_list in files_by_base.items():
                if len(file_list) <= 1:
                    continue  # Nessun conflitto
                
                # Verifica se esiste già un report per questo nome base
                # Usa il primo file per determinare il pattern di ricerca
                sample_file = file_list[0]
                sample_stem = sample_file.stem
                known_extensions = ['.pdf', '.p7m', '.p7s']
                clean_filename = sample_stem
                while clean_filename.lower().endswith(tuple(known_extensions)):
                    removed_any = False
                    for ext in known_extensions:
                        if clean_filename.lower().endswith(ext):
                            clean_filename = clean_filename[:-len(ext)]
                            removed_any = True
                            break
                    if not removed_any:
                        break
                
                # Per ogni file nel gruppo, verifica se esiste già un report con la STESSA data che verrà usata
                files_with_existing_reports = []
                for fp in file_list:
                    validation_date = self._prepare_validation_date(fp)
                    if validation_date:
                        date_str = validation_date.strftime("%Y-%m-%d")
                    else:
                        date_str = datetime.datetime.now().strftime("%Y-%m-%d")
                    
                    # Cerca report con la STESSA data
                    specific_pattern = f"validita-firma-digitale_{date_str}_{clean_filename}.pdf"
                    existing_reports = list(directory.glob(specific_pattern))
                    
                    if existing_reports:
                        files_with_existing_reports.append(fp)
                        logger.debug(f"   [SMART RETRY PRIORITY] File '{fp.name}' ha report esistente con data {date_str}")
                
                # Se almeno un file ha un report esistente con la stessa data, applica priorità
                if files_with_existing_reports:
                    logger.info(f"   [SMART RETRY PRIORITY] Trovati {len(file_list)} file con stesso nome base '{base_name}', {len(files_with_existing_reports)} hanno report esistente - applico priorità")
                    
                    # Separa i file per numero di estensioni e tipo
                    files_with_1_ext = []
                    files_with_2_ext = []
                    pdf_files = []
                    p7m_files = []
                    
                    for fp in file_list:
                        ext_count = count_extensions(fp)
                        if ext_count == 1:
                            files_with_1_ext.append(fp)
                        elif ext_count == 2:
                            files_with_2_ext.append(fp)
                        
                        if fp.suffix.lower() == '.pdf':
                            pdf_files.append(fp)
                        elif fp.suffix.lower() == '.p7m':
                            p7m_files.append(fp)
                    
                    # Priorità 1: Se ci sono file con 1 estensione vs 2 estensioni, preferisci quello con 1 estensione
                    if files_with_1_ext and files_with_2_ext:
                        logger.info(f"      Priorità: file con 1 estensione hanno priorità su file con 2 estensioni")
                        for fp in files_with_2_ext:
                            files_to_skip.add(fp.resolve())
                            logger.info(f"      Scartato '{fp.name}' (ha 2 estensioni, esiste file con 1 estensione)")
                    
                    # Priorità 2: Se stesso numero di estensioni, preferisci .pdf su .p7m
                    remaining_files = [fp for fp in file_list if fp.resolve() not in files_to_skip]
                    if len(remaining_files) > 1:
                        remaining_pdf = [fp for fp in remaining_files if fp.suffix.lower() == '.pdf']
                        remaining_p7m = [fp for fp in remaining_files if fp.suffix.lower() == '.p7m']
                        
                        if remaining_pdf and remaining_p7m:
                            logger.info(f"      Priorità: file .pdf hanno priorità su file .p7m")
                            for fp in remaining_p7m:
                                files_to_skip.add(fp.resolve())
                                logger.info(f"      Scartato '{fp.name}' (è .p7m, esiste file .pdf)")
            
            # Ora processa i file applicando la logica normale di smart retry
            for file_path in files:
                # Salta i file scartati dalla logica di priorità
                if file_path.resolve() in files_to_skip:
                    logger.info(f"   [SMART RETRY PRIORITY] Saltato '{file_path.name}' (priorità applicata)")
                    excluded_original_files.append(file_path.name)
                    excluded_count += 1
                    skipped_files.append(file_path)
                    self.results.append({
                        'file_path': str(file_path),
                        'verification_date': None,
                        'success': True,
                        'error': None,
                        'validation_status': 'Saltato (priorità smart retry)',
                        'validation_details': f'File saltato perché esiste già un report e altri file hanno priorità',
                        'skipped_by_smart_retry': True,
                        'timestamp': datetime.datetime.now().isoformat()
                    })
                    continue
                
                file_name = file_path.name
                is_report_file = False
                
                # STEP 1: Gestisci i file di validità (report già generati)
                # IMPORTANTE: Salta SEMPRE i file di report - sono file già generati da una precedente validazione
                # Non devono essere riprocessati
                if re.match(validity_pattern, file_name):
                    is_report_file = True
                    excluded_report_files.append(file_name)
                    logger.debug(f"   Ignorato file di report '{file_name}' - è un report già generato")
                    continue
                
                # STEP 2: Per ogni FILE ORIGINALE (non report), verifica se esiste già un report
                # Il nome del report è: validita-firma-digitale_{date}_{original_filename}
                # IMPORTANTE: Per i P7M con doppia estensione (.pdf.p7m, .p7m.p7m), il nome del report viene creato
                # rimuovendo TUTTE le estensioni note (.pdf, .p7m, .p7s) e aggiungendo sempre .pdf alla fine
                # Esempio: documento.2024.pdf.p7m -> rimuove .pdf.p7m -> clean_filename = "documento.2024"
                # Il report sarà: validita-firma-digitale_{date}_documento.2024.pdf
                # 
                # IMPORTANTE: Usa la STESSA logica di _create_validation_report per garantire il match corretto
                # _create_validation_report parte da file_path.stem (nome senza ultima estensione)
                # e rimuove tutte le estensioni note rimanenti
                
                file_stem = file_path.stem  # Nome senza l'ultima estensione (es: "documento.pdf" per "documento.pdf.p7m")
                file_ext = file_path.suffix
                
                # Determina come cercare il report in base al tipo di file
                # IMPORTANTE: Il report viene creato rimuovendo TUTTE le estensioni note (.pdf, .p7m, .p7s)
                # e aggiungendo sempre .pdf alla fine
                # Questo funziona sia per file con estensione singola che doppia (.pdf.p7m, .p7m.p7m)
                
                # Rimuovi TUTTE le estensioni note dal file_stem (stessa logica di _create_validation_report)
                # Es: documento.pdf.p7m -> stem = "documento.pdf" -> rimuove .pdf -> clean_filename = "documento"
                # Es: documento.p7m.p7m -> stem = "documento.p7m" -> rimuove .p7m -> clean_filename = "documento"
                # Es: documento.2024.pdf.p7m -> stem = "documento.2024.pdf" -> rimuove .pdf -> clean_filename = "documento.2024"
                clean_filename = file_stem
                known_extensions = ['.pdf', '.p7m', '.p7s']
                
                # Rimuovi tutte le estensioni note in sequenza (gestisce doppie estensioni)
                # Stessa logica di _create_validation_report
                logger.debug(f"   [SMART RETRY] File '{file_name}': stem iniziale = '{file_stem}', estensione = '{file_ext}'")
                while clean_filename.lower().endswith(tuple(known_extensions)):
                    # Rimuovi solo se termina con un'estensione nota
                    removed_any = False
                    for ext in known_extensions:
                        if clean_filename.lower().endswith(ext):
                            clean_filename = clean_filename[:-len(ext)]
                            logger.debug(f"   [SMART RETRY] Rimossa estensione '{ext}', clean_filename ora = '{clean_filename}'")
                            removed_any = True
                            break
                    if not removed_any:
                        break  # Nessuna estensione trovata, esci dal ciclo
                
                # Il report è sempre .pdf
                search_stem = clean_filename
                search_ext = ".pdf"
                logger.debug(f"   [SMART RETRY] File '{file_name}': clean_filename finale = '{clean_filename}', cercherà report con pattern '*_{clean_filename}.pdf'")
                
                # Determina la data di validazione che verrà usata per questo file
                # IMPORTANTE: Usa la stessa logica che verrà usata per creare il report
                validation_date = self._prepare_validation_date(file_path)
                if validation_date:
                    date_str = validation_date.strftime("%Y-%m-%d")
                else:
                    date_str = datetime.datetime.now().strftime("%Y-%m-%d")
                
                logger.debug(f"   File '{file_name}': data di validazione che verrà usata: {date_str}")
                
                # Cerca il report SOLO nella stessa directory del file originale
                # IMPORTANTE: Cerca SOLO nella stessa directory, NON in sottodirectory o directory diverse
                # Se il report è in una sottodirectory o in una directory diversa, il file deve essere processato
                search_dir = file_path.parent
                found_validity = False
                matching_report = None
                report_date_str = None
                
                # Pattern SPECIFICO per cercare report con la data che verrà usata
                # Il formato è: validita-firma-digitale_{date}_{filename}
                # Per P7M: cerca validita-firma-digitale_{date}_{file_stem}.pdf
                # Per altri: cerca validita-firma-digitale_{date}_{file_stem}{file_ext}
                specific_pattern = f"validita-firma-digitale_{date_str}_{search_stem}{search_ext}"
                
                if search_dir.exists():
                    # Cerca SOLO nella stessa directory (NON ricorsivamente, quindi senza **/)
                    validity_files = list(search_dir.glob(specific_pattern))
                    
                    if validity_files:
                        matching_report = validity_files[0]
                        report_date_str = date_str  # La data è già quella che cerchiamo
                        found_validity = True
                        logger.info(f"   Trovato report esistente con data {date_str} per file '{file_name}' nella stessa directory: {matching_report.name}")
                    else:
                        # Cerca anche report con altre date per logging informativo (solo nella stessa directory)
                        generic_pattern = f"validita-firma-digitale_*_{search_stem}{search_ext}"
                        other_reports = list(search_dir.glob(generic_pattern))
                        if other_reports:
                            # Estrai la data dal primo report trovato per logging
                            other_report_name = other_reports[0].name
                            date_match = re.search(r'validita-firma-digitale_(\d{4}-\d{2}-\d{2})_', other_report_name)
                            if date_match:
                                other_report_date = date_match.group(1)
                                logger.info(f"   File '{file_name}': trovato report con data diversa ({other_report_date} vs {date_str}) nella stessa directory - file verrà processato con nuova data")
                            else:
                                logger.debug(f"   File '{file_name}': trovato report ma impossibile estrarre data - file verrà processato")
                        else:
                            logger.debug(f"   File '{file_name}': nessun report esistente con data {date_str} nella stessa directory - file verrà processato")
                
                if found_validity and matching_report:
                    # File ORIGINALE già processato con la STESSA data di validazione
                    # Il report esiste già con questa data specifica, quindi non serve riprocessare il file originale
                    excluded_original_files.append(file_name)
                    excluded_count += 1
                    skipped_files.append(file_path)  # Aggiungi alla lista per controllo successivo
                    # Aggiungi ai risultati con flag skipped_by_smart_retry
                    self.results.append({
                        'file_path': str(file_path),
                        'verification_date': validation_date.isoformat() if validation_date else None,
                        'success': True,  # Non è un errore, è stato saltato perché già processato
                        'error': None,
                        'validation_status': 'Già processato (smart retry)',
                        'validation_details': f'File già processato con data {date_str}, report esistente: {matching_report.name}',
                        'skipped_by_smart_retry': True,
                        'timestamp': datetime.datetime.now().isoformat()
                    })
                    logger.info(f"   [SMART RETRY] Saltato FILE ORIGINALE '{file_name}' - già presente report con data {date_str}: {matching_report.name}")
                else:
                    # File originale da processare
                    # Non è stato trovato un report con la STESSA data di validazione che verrà usata
                    # Questo può accadere se:
                    # 1. Il file non è mai stato processato
                    # 2. Il file è stato processato con una data di validazione diversa (rivalidazione necessaria)
                    logger.info(f"   [SMART RETRY] File '{file_name}' da processare - nessun report esistente con data {date_str}")
                    filtered_files.append(file_path)
            
            # Log riepilogativo
            # excluded_count conta solo i file originali saltati (non i report)
            if excluded_count > 0 or excluded_report_files:
                logger.info(f"Smart retry completato:")
                if excluded_report_files:
                    logger.info(f"   File di report ignorati (non sono file originali): {len(excluded_report_files)}")
                if excluded_original_files:
                    logger.info(f"   File ORIGINALI saltati (già processati): {len(excluded_original_files)}")
                    logger.info(f"   File originali saltati: {', '.join(excluded_original_files[:5])}")
                    if len(excluded_original_files) > 5:
                        logger.info(f"   ... e altri {len(excluded_original_files) - 5} file originali")
            
            logger.info(f"File originali rimanenti da processare: {len(filtered_files)}")
            return filtered_files, skipped_files
            
        except Exception as e:
            logger.error(f"Errore nella logica di retry intelligente: {e}")
            return files, []
    

    
    def _verify_single_file(self, file_path: Path) -> Dict[str, Any]:
        """Verifica un singolo file tramite server DSS"""
        try:
            # Leggi il file
            with open(file_path, 'rb') as f:
                file_data = f.read()
            
            logger.info(f"Verifica DSS di {file_path.name}...")
            
            # Determina il tipo di documento
            document_type = self._detect_document_type(file_path)
            
            # Prepara la data di verifica
            validation_date = self._prepare_validation_date(file_path)
            
            # Invia richiesta al server DSS
            validation_result = self._send_validation_request(
                file_data, document_type, validation_date, self.report_type, file_path.name
            )
            
            if validation_result['success']:
                # Aggiungi la data di validazione al risultato
                validation_result['validation_date'] = validation_date.isoformat() if validation_date else None
                
                # Crea il report di validità
                report_path = self._create_validation_report(file_path, validation_result)
                
                # Calcola le firme non valide
                total_sig = validation_result.get('total_signatures', 0)
                valid_sig = validation_result.get('valid_signatures', 0)
                invalid_sig = total_sig - valid_sig
                overall_valid = validation_result.get('overall_valid', False)
                
                # IMPORTANTE: Se total_signatures = 0, il file non ha firme digitali
                # Non deve essere contato come "NON VALIDO" ma come "File non firmato"
                if total_sig == 0:
                    validation_status = 'File non firmato'
                    validation_details_msg = "NON FIRMATO - Nessuna firma digitale trovata nel file"
                    error_msg = 'File non firmato digitalmente'
                elif overall_valid:
                    validation_status = 'Firma valida'
                    validation_details_msg = f"Firme totali: {total_sig}, Firme valide: {valid_sig}"
                    error_msg = None
                else:
                    validation_status = 'Firma non valida'
                    validation_details_msg = f"Firme totali: {total_sig}, Firme non valide: {invalid_sig}"
                    error_msg = None
                
                return {
                    'file_path': str(file_path),
                    'verification_date': validation_date.isoformat() if validation_date else None,
                    'success': True,
                    'download_link': str(report_path),
                    'downloaded_file': str(report_path),
                    'validation_status': validation_status,
                    'validation_details': validation_details_msg,
                    'valid_indicators': ['Firma digitale valida'] if overall_valid and total_sig > 0 else [],
                    'problem_indicators': ['Firma digitale non valida'] if not overall_valid and total_sig > 0 else [],
                    'error': error_msg,
                    'response_time': None,
                    'verification_result': validation_result,
                    'timestamp': datetime.datetime.now().isoformat()
                }
            else:
                return {
                    'file_path': str(file_path),
                    'verification_date': validation_date.isoformat() if validation_date else None,
                    'success': False,
                    'download_link': None,
                    'downloaded_file': None,
                    'validation_status': 'Errore',
                    'validation_details': 'Errore durante la validazione',
                    'valid_indicators': [],
                    'problem_indicators': ['Errore di validazione'],
                    'error': validation_result.get('error', 'Errore sconosciuto'),
                    'response_time': None,
                    'verification_result': validation_result,
                    'timestamp': datetime.datetime.now().isoformat()
                }
                
        except Exception as e:
            logger.error(f"Errore durante la verifica DSS di {file_path}: {e}")
            return {
                'file_path': str(file_path),
                'verification_date': validation_date.isoformat() if validation_date else None,
                'success': False,
                'download_link': None,
                'downloaded_file': None,
                'validation_status': 'Errore',
                'validation_details': 'Errore durante la validazione',
                'valid_indicators': [],
                'problem_indicators': ['Errore di validazione'],
                'error': str(e),
                'response_time': None,
                'verification_result': None,
                'timestamp': datetime.datetime.now().isoformat()
            }
    
    # Metodo rimosso - ora usa la funzione comune has_digital_signature da digital_signature_utils
    
    def _detect_document_type(self, file_path: Path) -> str:
        """Rileva il tipo di documento in base all'estensione"""
        ext = file_path.suffix.lower()
        if ext == '.pdf':
            return 'PAdES'
        elif ext in ['.p7m', '.p7s']:
            return 'CAdES'
        else:
            return 'UNKNOWN'
    
    def _extract_signature_date_from_pdf(self, file_path: Path) -> Optional[datetime.datetime]:
        """Estrae la data di firma da un PDF firmato"""
        try:
            import fitz  # PyMuPDF
            
            doc = fitz.open(str(file_path))
            signature_date = None
            
            # Cerca firme nel documento
            for page_num in range(len(doc)):
                page = doc[page_num]
                # Cerca annotazioni di firma
                for annot in page.annots():
                    if annot.type[0] == 12:  # Tipo firma
                        # Prova a estrarre la data dalla firma
                        try:
                            # Cerca informazioni sulla firma
                            sig_info = annot.get_sigref()
                            if sig_info:
                                # La data potrebbe essere in sig_info
                                if hasattr(sig_info, 'date'):
                                    signature_date = sig_info.date
                                    break
                        except:
                            pass
            
            # Se non trovata tramite annotazioni, cerca nei metadati
            if not signature_date:
                try:
                    metadata = doc.metadata
                    if 'creationDate' in metadata:
                        # Prova a parsare la data di creazione
                        date_str = metadata['creationDate']
                        if date_str:
                            # Formato tipico: D:20231201120000+01'00'
                            if date_str.startswith('D:'):
                                date_str = date_str[2:16]  # Rimuovi 'D:' e timezone
                                signature_date = datetime.datetime.strptime(date_str, '%Y%m%d%H%M%S')
                except:
                    pass
            
            doc.close()
            
            if signature_date:
                logger.info(f"Data di firma estratta da {file_path.name}: {signature_date}")
            else:
                logger.info(f"Nessuna data di firma trovata in {file_path.name}")
            
            return signature_date
            
        except ImportError:
            logger.warning("PyMuPDF non disponibile, impossibile estrarre data di firma")
            return None
        except Exception as e:
            logger.warning(f"Errore nell'estrazione della data di firma da {file_path.name}: {e}")
            return None

    def _extract_signature_date_from_cades(self, file_path: Path) -> Optional[datetime.datetime]:
        """Estrae la data di firma da un file CAdES (P7M/P7S) usando lo stesso approccio di postecert_batch_verifier"""
        try:
            # Prova prima con pyhanko (come in postecert_batch_verifier)
            try:
                from pyhanko.sign.validation import validate_cms_signature, ValidationContext
                from asn1crypto import cms
                
                with open(file_path, 'rb') as f:
                    content = f.read()
                
                # Crea un contesto di validazione
                validation_context = ValidationContext(
                    trust_roots=None,
                    allow_fetching=True,
                    revocation_mode='soft-fail'
                )
                
                # Parsa il contenuto come SignedData
                signed_data = cms.SignedData.load(content)
                logger.debug(f"SignedData parsato per {file_path.name}")
                
                # Valida la firma CMS e estrai informazioni
                validation_result = validate_cms_signature(signed_data, validation_context=validation_context)
                
                if validation_result:
                    # Cerca la data di firma nel risultato della validazione
                    if hasattr(validation_result, 'signing_time'):
                        signing_time = validation_result.signing_time
                        if signing_time:
                            logger.info(f"Data di firma CAdES trovata con pyhanko: {signing_time}")
                            return signing_time
                    
                    # Cerca nei metadati della firma
                    if hasattr(validation_result, 'signature_info'):
                        sig_info = validation_result.signature_info
                        date_fields = ['signing_time', 'signingTime', 'timeOfSigning', 'signingDate']
                        for field in date_fields:
                            if hasattr(sig_info, field):
                                date_value = getattr(sig_info, field)
                                if date_value:
                                    if hasattr(date_value, 'strftime'):
                                        return date_value
                                    elif isinstance(date_value, str):
                                        for fmt in ['%Y-%m-%dT%H:%M:%S', '%Y%m%d%H%M%S', '%Y-%m-%d %H:%M:%S']:
                                            try:
                                                parsed_date = datetime.datetime.strptime(date_value, fmt)
                                                logger.info(f"Data di firma CAdES trovata: {parsed_date}")
                                                return parsed_date
                                            except ValueError:
                                                continue
                
            except ImportError:
                logger.debug("pyhanko non disponibile, uso fallback")
            except Exception as e:
                logger.debug(f"Errore con pyhanko: {e}")
            
            # Fallback: analisi binaria con pattern regex (come in postecert_batch_verifier)
            return self._extract_cades_date_fallback(file_path)
            
        except Exception as e:
            logger.warning(f"Errore nell'estrazione della data di firma da {file_path.name}: {e}")
            return None

    def _extract_cades_date_fallback(self, file_path: Path) -> Optional[datetime.datetime]:
        """Metodo di fallback per estrarre la data di firma da file CAdES (come in postecert_batch_verifier)"""
        try:
            import re
            
            logger.debug(f"Tentativo fallback per CAdES: {file_path.name}")
            
            # Prova con analisi binaria per cercare pattern di data
            with open(file_path, 'rb') as f:
                content = f.read()
            
            # Cerca pattern di data nel contenuto binario
            date_patterns = [
                rb'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})',  # ISO format
                rb'(\d{4}\d{2}\d{2}\d{2}\d{2}\d{2})',        # YYYYMMDDHHMMSS
                rb'(\d{2}/\d{2}/\d{4})',                     # DD/MM/YYYY
                rb'(\d{4}/\d{2}/\d{2})',                     # YYYY/MM/DD
            ]
            
            for pattern in date_patterns:
                matches = re.findall(pattern, content)
                if matches:
                    date_str = matches[0].decode('utf-8', errors='ignore')
                    logger.debug(f"Pattern data trovato: {date_str}")
                    
                    # Prova a parsare la data
                    for fmt in ['%Y-%m-%dT%H:%M:%S', '%Y%m%d%H%M%S', '%d/%m/%Y', '%Y/%m/%d']:
                        try:
                            parsed_date = datetime.datetime.strptime(date_str, fmt)
                            logger.info(f"Data di firma CAdES estratta (fallback): {parsed_date}")
                            return parsed_date
                        except ValueError:
                            continue
            
            logger.debug("Nessuna data di firma trovata con analisi binaria")
            return None
            
        except Exception as e:
            logger.debug(f"Errore nel fallback CAdES: {e}")
            return None

    def _prepare_validation_date(self, file_path: Path) -> Optional[datetime.datetime]:
        """
        Prepara la data di verifica per il file.
        Usa la funzione comune testata extract_signature_date da digital_signature_utils.
        Questa funzione è stata testata e funziona correttamente anche per firme non valide.
        """
        if self.verification_date:
            # Se è specificata una data di verifica manuale, usa quella
            # Imposta l'ora a mezzanotte per coerenza
            validation_date = datetime.datetime.combine(self.verification_date.date(), datetime.time())
            logger.info(f"Usando data di verifica specifica per {file_path.name}: {validation_date}")
            return validation_date
        
        # Usa la classe SignatureDateExtractor per estrarre la data di firma
        if DIGITAL_SIGNATURE_UTILS_AVAILABLE:
            try:
                # Forza il reload del modulo per evitare problemi di caching
                import importlib
                import digital_signature_utils
                importlib.reload(digital_signature_utils)
                # Ricarica SignatureDateExtractor dopo il reload
                from digital_signature_utils import SignatureDateExtractor as ReloadedSignatureDateExtractor
                
                extractor = ReloadedSignatureDateExtractor()
                signature_date = extractor.extract(file_path)
                if signature_date:
                    logger.info(f"Usando data di firma estratta per {file_path.name}: {signature_date}")
                    return signature_date
                else:
                    logger.warning(f"Nessuna data estratta per {file_path.name}")
            except Exception as e:
                logger.error(f"Errore nell'estrazione data per {file_path.name}: {e}")
                import traceback
                logger.error(traceback.format_exc())
        else:
            logger.error(f"SignatureDateExtractor non disponibile! DIGITAL_SIGNATURE_UTILS_AVAILABLE={DIGITAL_SIGNATURE_UTILS_AVAILABLE}")
        
        # Se non e' specificata una data e non e' stata estratta, usa la data corrente
        logger.info(f"Usando data corrente per {file_path.name}")
        return datetime.datetime.now()
    
    def _send_validation_request(self, file_data: bytes, document_type: str, 
                                validation_date: Optional[datetime.datetime], 
                                report_type: str = "SIMPLE",
                                filename: str = "signed-document") -> Dict[str, Any]:
        """Invia richiesta di validazione al server DSS con il tipo di report specificato"""
        try:
            validate_url = urljoin(self.server_url, "/api/validate")

            file_b64 = base64.b64encode(file_data).decode()

            # Prepara gli header base
            headers = {
                'Content-Type': 'application/json'#,
                #'X-Document-Type': document_type
            }

            # Costruzione payload JSON
            payload = {
                "file": file_b64,
                "reportType": report_type.lower(),
                "filename": filename,
            }
            
            # Aggiungi data di validazione se specificata
            if validation_date:
                # Log dettagliato della data ricevuta
                logger.info(f"[DEBUG] Data ricevuta da _prepare_validation_date: {validation_date}")
                logger.info(f"[DEBUG] Tipo: {type(validation_date)}")
                logger.info(f"[DEBUG] tzinfo: {validation_date.tzinfo}")
                logger.info(f"[DEBUG] isoformat: {validation_date.isoformat() if hasattr(validation_date, 'isoformat') else 'N/A'}")
                
                # Formatta in ISO 8601 con timezone e offset
                # Se il datetime è naive (senza timezone), lo considera UTC
                # (come in installer-completo: le date estratte dai PDF sono già in UTC)
                if validation_date.tzinfo is None:
                    # Assumiamo che la data fornita sia in UTC
                    validation_date = validation_date.replace(tzinfo=datetime.timezone.utc)
                    logger.info(f"[DEBUG] Data naive convertita in UTC: {validation_date.isoformat()}")
                else:
                    # Se ha un timezone, converti correttamente in UTC
                    from datetime import timezone
                    original_date_with_tz = validation_date
                    # Se è già in UTC, non serve convertire (ottimizzazione)
                    if validation_date.tzinfo == timezone.utc:
                        logger.info(f"[DEBUG] Data già in UTC: {validation_date.isoformat()}")
                    else:
                        validation_date = validation_date.astimezone(timezone.utc)
                        logger.info(f"[DEBUG] Data con timezone convertita: {original_date_with_tz.isoformat()} -> {validation_date.isoformat()} (UTC)")
                
                # Usa isoformat() per ottenere ISO 8601 completo con timezone e offset
                validation_date_str = validation_date.isoformat()
                #headers['X-Validation-Date'] = validation_date_str
                payload["validationDate"] = validation_date_str
                logger.info(f"[DEBUG] Data di validazione finale inviata al server: {validation_date_str}")
            else:
                logger.info("Nessuna data di validazione specificata, uso data corrente")
            
            # Log della richiesta completa
            logger.info(f"URL richiesta: {validate_url}")
            logger.info(f"Headers: {headers}")
            logger.info(f"Dimensione file: {len(file_data)} bytes")
            logger.info(f"Nome file inviato al server: {filename}")
            logger.info(f"Tipo report richiesto: {report_type}")
            
            # Aggiungi il tipo di report agli header
            #headers['X-Report-Type'] = report_type
            
            logger.info(f"Inviando richiesta per report {report_type}...")
            logger.debug(f"Headers finali: {headers}")
            
            # Per HTTPS su localhost, disabilita la verifica del certificato SSL (self-signed)
            verify_ssl = not (self.server_url.startswith('https://localhost') or self.server_url.startswith('https://127.0.0.1'))
            response = requests.post(
                validate_url,
                json=payload,
                headers=headers,
                timeout=60,
                verify=verify_ssl,
                auth=self.auth
            )
            logger.info(f"Risposta {report_type}: Status {response.status_code}")
            
            if response.status_code == 200:
                # Log del contenuto della risposta per debug
                logger.debug(f"Contenuto risposta: {response.text[:500]}...")
                logger.debug(f"Content-Type: {response.headers.get('Content-Type', 'N/A')}")
                
                # Controlla se la risposta è un PDF diretto
                content_type = response.headers.get('Content-Type', '').lower()
                if 'application/pdf' in content_type or response.content.startswith(b'%PDF-'):
                    logger.info(f"Server DSS ha restituito PDF diretto per report {report_type}")
                    # Estrai l'informazione di validità dal PDF cercando "TOTAL_PASSED" (supporta sia SIMPLE che DETAILED)
                    overall_valid, extracted_info = self._extract_validation_status_from_pdf(response.content, report_type)
                    
                    # Gestisci il caso in cui overall_valid è None (non determinato)
                    if overall_valid is None:
                        # Se non possiamo determinarlo, NON assumiamo True automaticamente
                        # Solo se troviamo esplicitamente "TOTAL_PASSED" consideriamo valido
                        logger.warning(f"[DSS {report_type}] Impossibile determinare overall_valid dal PDF (non trovato 'TOTAL_PASSED'). Impostiamo False.")
                        overall_valid = False
                    
                    if extracted_info is not None:
                        logger.info(f"Informazione di validità estratta dal PDF DSS ({report_type}): overall_valid={overall_valid}, {extracted_info}")
                    else:
                        # Se l'estrazione fallisce o non trova indicatori espliciti
                        if overall_valid is False:
                            logger.warning(f"[DSS {report_type}] Trovati indicatori di invalidità o nessun indicatore esplicito trovato. overall_valid=False.")
                        else:
                            logger.info(f"[DSS {report_type}] Trovato 'TOTAL_PASSED'. overall_valid=True.")
                    
                    # Estrai total_signatures dal PDF
                    # Se TOTAL_PASSED è presente ma non riusciamo a estrarre i numeri, assumiamo almeno 1 firma valida
                    # Se TOTAL_PASSED non è presente e non riusciamo a estrarre, usiamo 0 (file non firmato)
                    if overall_valid is True and extracted_info:
                        # Se TOTAL_PASSED è True, c'è almeno una firma valida
                        total_sig_from_pdf = extracted_info.get('total_signatures', 1)  # Default 1 se TOTAL_PASSED
                        valid_sig_from_pdf = extracted_info.get('valid_signatures', 1)  # Default 1 se TOTAL_PASSED
                    elif overall_valid is True and not extracted_info:
                        # TOTAL_PASSED presente ma non riusciamo a estrarre i numeri -> almeno 1 firma valida
                        total_sig_from_pdf = 1
                        valid_sig_from_pdf = 1
                        logger.info(f"[DSS {report_type}] TOTAL_PASSED trovato ma non riusciamo a estrarre total/valid signatures dal PDF, assumiamo 1 firma valida")
                    else:
                        # TOTAL_PASSED non presente o False -> usa valori estratti o 0
                        total_sig_from_pdf = extracted_info.get('total_signatures', 0) if extracted_info else 0
                        valid_sig_from_pdf = extracted_info.get('valid_signatures', 0) if extracted_info else 0
                    
                    return {
                        'success': True,
                        'document_type': document_type,
                        'validation_date': validation_date.isoformat() if validation_date else None,
                        'total_signatures': total_sig_from_pdf,
                        'valid_signatures': valid_sig_from_pdf,
                        'certificates_count': 0,
                        'overall_valid': overall_valid,
                        'signature_results': [],
                        'simple_report': None,
                        'detailed_report': None,
                        'diagnostic_data': None,
                        'report_pdf': response.content,  # PDF diretto
                        'report_type': report_type
                    }
                
                # Parse della risposta JSON
                try:
                    data = response.json()
                except json.JSONDecodeError as e:
                    logger.error(f"Errore nel parsing JSON: {e}")
                    logger.error(f"Contenuto risposta completo: {response.text}")
                    return {
                        'success': False,
                        'error': f'Risposta non JSON valida: {str(e)}',
                        'response': response.text
                    }
                
                # Estrai il PDF del report se disponibile
                report_pdf = None
                if data.get('reportPdf'):
                    try:
                        report_pdf = base64.b64decode(data['reportPdf'])
                    except Exception as e:
                        logger.warning(f"Errore nel decode del PDF {report_type}: {e}")
                
                # Estrai overall_valid dalla risposta JSON
                # Se non presente, cerca nel PDF del report se disponibile
                overall_valid_json = data.get('overallValid', False)
                overall_valid_final = overall_valid_json
                
                # Valori di default dal JSON
                total_sig_final = data.get('totalSignatures', 0)
                valid_sig_final = data.get('validSignatures', 0)
                
                # Se c'è un report PDF nella risposta JSON, estrai la validità anche da quello
                # per conferma (priorità a "TOTAL_PASSED" se presente)
                if report_pdf:
                    overall_valid_pdf, extracted_info = self._extract_validation_status_from_pdf(report_pdf, report_type)
                    if overall_valid_pdf is not None:
                        # Se troviamo "TOTAL_PASSED" nel PDF, usa quello (più affidabile)
                        overall_valid_final = overall_valid_pdf
                        logger.info(f"[DSS {report_type}] Validità dal PDF (TOTAL_PASSED): {overall_valid_pdf}, dal JSON: {overall_valid_json}")
                    elif overall_valid_json:
                        # Se non troviamo nel PDF ma JSON dice True, usa JSON
                        overall_valid_final = overall_valid_json
                        logger.info(f"[DSS {report_type}] Validità dal JSON: {overall_valid_json} (PDF non contiene 'TOTAL_PASSED')")
                    else:
                        # Se nessuno dice True, usa False
                        overall_valid_final = False
                        logger.info(f"[DSS {report_type}] Nessun indicatore di validità trovato. overall_valid=False.")
                    
                    # IMPORTANTE: Usa i valori estratti dal PDF se disponibili (più affidabili)
                    # Il PDF contiene il pattern "X valid signatures, out of Y" che è la fonte di verità
                    if extracted_info:
                        total_sig_from_pdf = extracted_info.get('total_signatures')
                        valid_sig_from_pdf = extracted_info.get('valid_signatures')
                        if total_sig_from_pdf is not None:
                            total_sig_final = total_sig_from_pdf
                            logger.info(f"[DSS {report_type}] total_signatures dal PDF: {total_sig_final} (era {data.get('totalSignatures', 0)} dal JSON)")
                        if valid_sig_from_pdf is not None:
                            valid_sig_final = valid_sig_from_pdf
                            logger.info(f"[DSS {report_type}] valid_signatures dal PDF: {valid_sig_final} (era {data.get('validSignatures', 0)} dal JSON)")
                
                return {
                    'success': True,
                    'document_type': data.get('documentType', document_type),
                    'validation_date': data.get('validationDate'),
                    'total_signatures': total_sig_final,
                    'valid_signatures': valid_sig_final,
                    'certificates_count': data.get('certificatesCount', 0),
                    'overall_valid': overall_valid_final,
                    'signature_results': data.get('signatureResults', []),
                    'simple_report': data.get('simpleReport'),
                    'detailed_report': data.get('detailedReport'),
                    'diagnostic_data': data.get('diagnosticData'),
                    'report_pdf': report_pdf,
                    'report_type': report_type
                }
            else:
                error_msg = f'Server DSS ha restituito status {report_type}: {response.status_code}'
                return {
                    'success': False,
                    'error': error_msg,
                    'response': response.text
                }
                
        except Exception as e:
            logger.error(f"Errore nella richiesta al server DSS: {e}")
            return {
                'success': False,
                'error': str(e)
            }
    
    def _create_validation_report(self, file_path: Path, validation_result: Dict[str, Any]) -> Path:
        """Crea il report di validità per il file con entrambi i report SIMPLE e DETAILED"""
        try:
            # Determina il nome del file di output
            file_stem = file_path.stem
            file_ext = file_path.suffix
            
            # Data per il nome del file - usa la data di validazione se disponibile
            if validation_result.get('validation_date'):
                # Usa la data di validazione dal risultato
                validation_date_str = validation_result['validation_date']
                if isinstance(validation_date_str, str):
                    # Se è una stringa, prova a parsarla
                    try:
                        parsed_date = datetime.datetime.fromisoformat(validation_date_str.replace('Z', '+00:00'))
                        date_str = parsed_date.strftime("%Y-%m-%d")
                    except:
                        date_str = datetime.datetime.now().strftime("%Y-%m-%d")
                else:
                    date_str = validation_date_str.strftime("%Y-%m-%d")
            elif self.verification_date:
                date_str = self.verification_date.strftime("%Y-%m-%d")
            else:
                date_str = datetime.datetime.now().strftime("%Y-%m-%d")
            
            # Nome del file di output - rimuovi solo le estensioni note (.pdf, .p7m, .p7s) e aggiungi sempre .pdf
            clean_filename = file_path.stem  # Nome senza l'ultima estensione
            # Per file con estensioni multiple (es: documento.pdf.p7m), rimuovi solo le estensioni note
            # NON rimuovere punti che fanno parte del nome del file (es: documento.2024.pdf.p7m -> documento.2024)
            known_extensions = ['.pdf', '.p7m', '.p7s']
            while clean_filename.lower().endswith(tuple(known_extensions)):
                # Rimuovi solo se termina con un'estensione nota
                for ext in known_extensions:
                    if clean_filename.lower().endswith(ext):
                        clean_filename = clean_filename[:-len(ext)]
                        break
                else:
                    break  # Nessuna estensione trovata, esci dal ciclo
            
            # IMPORTANTE: NON rimuovere il pattern di naming precedente se presente
            # Se il file ha già il pattern (es: validita-firma-digitale_2024-01-15_documento.pdf),
            # il nuovo report deve mantenere il nome completo:
            # validita-firma-digitale_{new_date}_validita-firma-digitale_2024-01-15_documento.pdf
            # Questo permette di tracciare la storia delle validazioni
            logger.debug(f"Nome file originale (con pattern se presente): {clean_filename}")
            
            # Usa il pattern configurato dall'utente per creare il nome del report
            # Il pattern può essere "validita-firma-digitale_{date}_{filename}" o simile
            try:
                # Sostituisci {date} e {filename} nel pattern configurato
                report_filename = self.naming_pattern.replace('{date}', date_str).replace('{filename}', clean_filename)
                # Assicurati che finisca con .pdf
                if not report_filename.endswith('.pdf'):
                    report_filename += '.pdf'
            except Exception as e:
                # Fallback al pattern hardcoded se il pattern configurato non è valido
                logger.warning(f"Errore nell'uso del pattern configurato '{self.naming_pattern}': {e}. Uso pattern di default.")
                report_filename = f"validita-firma-digitale_{date_str}_{clean_filename}.pdf"
            
            # Determina la directory di output
            # Se input_dir e download_dir sono la stessa, crea il report nella stessa directory del file originale
            # Altrimenti, usa temp_output_dir con struttura relativa (verrà spostato dopo)
            if hasattr(self, '_download_dir') and self._download_dir:
                download_dir_path = Path(self._download_dir).resolve()
                input_dir_path = Path(self.input_base_dir).resolve() if self.input_base_dir else None
                
                # Se download_dir == input_dir, crea il report nella stessa directory del file originale
                if input_dir_path and download_dir_path == input_dir_path:
                    output_dir = file_path.parent
                    logger.debug(f"Report creato nella stessa directory del file originale: {output_dir}")
                else:
                    # Usa temp_output_dir con struttura relativa
                    if self.input_base_dir and file_path.is_relative_to(self.input_base_dir):
                        relative_path = file_path.relative_to(self.input_base_dir)
                        output_dir = self.temp_output_dir / relative_path.parent
                    else:
                        output_dir = self.temp_output_dir
                    logger.debug(f"Report creato in temp_output_dir con struttura relativa: {output_dir}")
            else:
                # Fallback: usa temp_output_dir con struttura relativa
                if self.input_base_dir and file_path.is_relative_to(self.input_base_dir):
                    relative_path = file_path.relative_to(self.input_base_dir)
                    output_dir = self.temp_output_dir / relative_path.parent
                else:
                    output_dir = self.temp_output_dir
                logger.debug(f"Report creato in temp_output_dir (fallback): {output_dir}")
            
            # Crea la directory se non esiste
            output_dir.mkdir(parents=True, exist_ok=True)
            
            # Salva il report PDF se disponibile
            report_path = None
            if validation_result.get('report_pdf'):
                report_type = validation_result.get('report_type', 'SIMPLE')
                
                # Controlla se esiste già un report con lo stesso nome e aggiungi suffisso se necessario
                base_report_path = output_dir / report_filename
                if base_report_path.exists():
                    # Il file esiste già, aggiungi suffisso _2.pdf, _3.pdf, ecc.
                    base_name = report_filename[:-4]  # Rimuovi .pdf
                    counter = 2
                    while True:
                        new_report_filename = f"{base_name}_{counter}.pdf"
                        new_report_path = output_dir / new_report_filename
                        if not new_report_path.exists():
                            report_path = new_report_path
                            logger.info(f"Report con nome '{report_filename}' già esistente, salvato come '{new_report_filename}'")
                            break
                        counter += 1
                else:
                    report_path = base_report_path
                
                with open(report_path, 'wb') as f:
                    f.write(validation_result['report_pdf'])
                logger.info(f"Report {report_type} salvato: {report_path}")
            
            # Se nessun PDF è disponibile, crea un file di testo con i risultati
            if not report_path:
                # Usa lo stesso pattern per il file di testo
                txt_filename = report_filename.replace('.pdf', '.txt')
                txt_path = output_dir / txt_filename
                with open(txt_path, 'w', encoding='utf-8') as f:
                    f.write(f"Report di validità per: {file_path.name}\n")
                    f.write(f"Data di verifica: {validation_result.get('validation_date', 'N/A')}\n")
                    f.write(f"Tipo documento: {validation_result.get('document_type', 'N/A')}\n")
                    f.write(f"Firme totali: {validation_result.get('total_signatures', 0)}\n")
                    f.write(f"Firme valide: {validation_result.get('valid_signatures', 0)}\n")
                    f.write(f"Risultato: {'VALIDO' if validation_result.get('overall_valid') else 'NON VALIDO'}\n")
                logger.info(f"Report testo salvato: {txt_path}")
                return txt_path
            
            return report_path
            
        except Exception as e:
            logger.error(f"Errore nella creazione del report: {e}")
            return file_path
    
    def _move_temp_files_to_final_dir(self, final_dir: str) -> List[Path]:
        """Sposta i file dalla cartella temporanea alla directory finale"""
        try:
            final_path = Path(final_dir)
            final_path.mkdir(parents=True, exist_ok=True)
            
            moved_files = []
            
            # Verifica che la cartella temporanea esista
            if not self.temp_output_dir.exists():
                logger.warning(f"Cartella temporanea non esiste: {self.temp_output_dir}")
                return []
            
            # Sposta tutti i file dalla cartella temporanea
            temp_files = list(self.temp_output_dir.rglob('*'))
            logger.debug(f"File nella cartella temporanea: {len([f for f in temp_files if f.is_file()])}")
            
            for temp_file in temp_files:
                if temp_file.is_file():
                    # Mantieni la struttura delle directory
                    relative_path = temp_file.relative_to(self.temp_output_dir)
                    final_file_path = final_path / relative_path
                    
                    # Crea la directory di destinazione se non esiste
                    final_file_path.parent.mkdir(parents=True, exist_ok=True)
                    
                    # Sposta il file
                    shutil.move(str(temp_file), str(final_file_path))
                    moved_files.append(final_file_path)
                    logger.debug(f"File spostato: {temp_file.name} -> {final_file_path}")
            
            logger.info(f"Spostati {len(moved_files)} file dalla cartella temporanea alla directory finale")
            return moved_files
            
        except Exception as e:
            logger.error(f"Errore nello spostamento dei file: {e}")
            return []
    
    def _extract_validation_status_from_pdf(self, pdf_content: bytes, report_type: str = "SIMPLE") -> tuple[bool, Optional[Dict[str, Any]]]:
        """
        Estrae l'informazione di validità dal PDF del report.
        Metodo personalizzabile per tipo di verifier e report.
        
        Args:
            pdf_content: Contenuto binario del PDF
            report_type: Tipo di report (SIMPLE, DETAILED)
            
        Returns:
            Tuple (overall_valid: bool, extracted_info: Optional[Dict])
        """
        return self._extract_dss_validation_status_from_pdf(pdf_content, report_type)
    
    def _extract_dss_validation_status_from_pdf(self, pdf_content: bytes, report_type: str = "SIMPLE") -> tuple[bool, Optional[Dict[str, Any]]]:
        """
        Estrae l'informazione di validità dal PDF del report DSS.
        Cerca l'indicatore TOTAL_PASSED nel PDF (specifico per DSS).
        
        Args:
            pdf_content: Contenuto binario del PDF
            report_type: Tipo di report (SIMPLE, DETAILED)
            
        Returns:
            Tuple (overall_valid: bool, extracted_info: Optional[Dict])
        """
        try:
            import fitz  # PyMuPDF
            import io
            import re
            
            # Apri il PDF dal contenuto binario
            pdf_stream = io.BytesIO(pdf_content)
            doc = fitz.open(stream=pdf_stream, filetype="pdf")
            
            # Estrai tutto il testo dal PDF
            full_text = ""
            for page_num in range(len(doc)):
                page = doc[page_num]
                full_text += page.get_text() + "\n"
            
            doc.close()
            
            # Cerca l'indicatore TOTAL_PASSED (case-insensitive) - specifico per DSS
            text_lower = full_text.lower()
            # Inizializza a None per distinguere tra "non trovato" e "trovato False"
            overall_valid = None  # None = non determinato, True/False = determinato
            extracted_info = {}
            
            # Pattern specifici per DSS report - cerca varie forme di TOTAL_PASSED
            # Supporta: TOTAL_PASSED, total_passed, TOTAL-PASSED, totalPassed, etc.
            dss_validation_patterns = {
                'primary': [
                    # Pattern con underscore o dash
                    r'total[-_]?passed\s*[=:]\s*(true|1|yes)',
                    r'total[-_]?passed\s*:\s*(true|1|yes)',
                    # Pattern con camelCase
                    r'totalPassed\s*[=:]\s*(true|1|yes)',
                    r'totalPassed\s*:\s*(true|1|yes)',
                    # Pattern generici (cattura qualsiasi variante)
                    r'total.*?passed.*?(true|1|yes)',
                    # Pattern senza separatore (TOTALPASSED)
                    r'totalpassed\s*[=:]\s*(true|1|yes)',
                ],
                'contextual': {
                    'valid_keywords': ['total_passed', 'total-passed', 'totalpassed', 'all passed', 'validation successful'],
                    'invalid_keywords': ['false', '0', 'no', 'failed', 'fail', 'total.*passed.*false']
                }
            }
            
            # Log del testo estratto per debug (prime 500 caratteri)
            logger.debug(f"[DSS {report_type}] Testo estratto dal PDF (primi 500 char): {full_text[:500]}")
            logger.debug(f"[DSS {report_type}] Testo estratto completo: lunghezza {len(full_text)} caratteri")
            
            # Cerca il pattern "TOTAL_PASSED" per entrambe le tipologie di report (SIMPLE e DETAILED)
            # I report SIMPLE contengono "Indication: TOTAL_PASSED"
            # I report DETAILED contengono solo "TOTAL_PASSED" senza "Indication:"
            # Cerchiamo solo "TOTAL_PASSED" per supportare entrambe le tipologie
            total_passed_patterns = [
                r'total_passed',
                r'total-passed',
                r'totalpassed',
                r'total\s+passed',
            ]
            
            found_total_passed = False
            for pattern in total_passed_patterns:
                match = re.search(pattern, text_lower, re.IGNORECASE)
                if match:
                    found_total_passed = True
                    # TOTAL_PASSED trovato, ma dobbiamo verificare che tutte le firme siano valide
                    # La verifica verrà fatta dopo l'estrazione di total_signatures e valid_signatures
                    logger.info(f"[DSS {report_type}] Trovato pattern 'TOTAL_PASSED'")
                    logger.debug(f"[DSS {report_type}] Pattern trovato: '{match.group(0)}'")
                    break
            
            # Se non trova "TOTAL_PASSED", NON assumiamo True
            # Solo "TOTAL_PASSED" esplicito viene considerato valido per DSS
            if not found_total_passed:
                logger.debug(f"[DSS {report_type}] 'TOTAL_PASSED' non trovato nel PDF. overall_valid rimane None (verrà impostato a False).")
            
            # NOTA: Cerchiamo solo "TOTAL_PASSED" per supportare sia SIMPLE che DETAILED report
            
            # Estrazione informazioni aggiuntive (comune per SIMPLE e DETAILED)
            try:
                # Cerca prima l'indicatore specifico "0 valid signatures, out of 0" o pattern simili
                # Questo indica che il file non ha firme digitali
                zero_signatures_patterns = [
                    r'0\s+valid\s+signatures?\s*,\s*out\s+of\s+0',
                    r'0\s+valid\s+signatures?\s*out\s+of\s+0',
                    r'valid\s+signatures?\s*:\s*0\s*,\s*total\s*:\s*0',
                    r'valid\s+signatures?\s*0\s*out\s+of\s+0',
                    r'signature\s+status.*?0\s+valid.*?out\s+of\s+0',
                ]
                
                found_zero_signatures = False
                for pattern in zero_signatures_patterns:
                    if re.search(pattern, text_lower):
                        found_zero_signatures = True
                        logger.info(f"[DSS {report_type}] Trovato indicatore '0 valid signatures, out of 0' - file non firmato")
                        extracted_info['total_signatures'] = 0
                        extracted_info['valid_signatures'] = 0
                        break
                
                # Se non trovato l'indicatore specifico, cerca i pattern normali
                if not found_zero_signatures:
                    # Pattern principale: "Signatures status: X valid signatures, out of Y" (formato esatto del server DSS)
                    signatures_status_pattern = re.search(r'signatures?\s+status\s*:\s*(\d+)\s+valid\s+signatures?\s*,\s*out\s+of\s+(\d+)', text_lower)
                    if signatures_status_pattern:
                        extracted_info['valid_signatures'] = int(signatures_status_pattern.group(1))
                        extracted_info['total_signatures'] = int(signatures_status_pattern.group(2))
                        logger.info(f"[DSS {report_type}] Trovato pattern 'Signatures status: X valid signatures, out of Y': {extracted_info['valid_signatures']} valid out of {extracted_info['total_signatures']} total")
                    else:
                        # Pattern alternativo: "X valid signatures, out of Y" o "X valid signatures out of Y"
                        valid_out_of_pattern = re.search(r'(\d+)\s+valid\s+signatures?\s*,\s*out\s+of\s+(\d+)', text_lower)
                        if valid_out_of_pattern:
                            extracted_info['valid_signatures'] = int(valid_out_of_pattern.group(1))
                            extracted_info['total_signatures'] = int(valid_out_of_pattern.group(2))
                            logger.debug(f"[DSS {report_type}] Trovato pattern 'X valid signatures, out of Y': {extracted_info['valid_signatures']} valid out of {extracted_info['total_signatures']} total")
                        else:
                            # Pattern alternativo senza virgola: "X valid signatures out of Y"
                            valid_out_of_pattern2 = re.search(r'(\d+)\s+valid\s+signatures?\s+out\s+of\s+(\d+)', text_lower)
                            if valid_out_of_pattern2:
                                extracted_info['valid_signatures'] = int(valid_out_of_pattern2.group(1))
                                extracted_info['total_signatures'] = int(valid_out_of_pattern2.group(2))
                                logger.debug(f"[DSS {report_type}] Trovato pattern 'X valid signatures out of Y': {extracted_info['valid_signatures']} valid out of {extracted_info['total_signatures']} total")
                    
                    # Se non trovato con pattern "out of", usa i pattern standard
                    if 'total_signatures' not in extracted_info:
                        total_match = re.search(r'total[_\s]?signatures?\s*[=:]\s*(\d+)', text_lower)
                        if total_match:
                            extracted_info['total_signatures'] = int(total_match.group(1))
                    if 'valid_signatures' not in extracted_info:
                        valid_match = re.search(r'valid[_\s]?signatures?\s*[=:]\s*(\d+)', text_lower)
                        if valid_match:
                            extracted_info['valid_signatures'] = int(valid_match.group(1))
                    
                    # Se total_signatures = 0 e valid_signatures = 0, il file non è firmato
                    if extracted_info.get('total_signatures', 0) == 0 and extracted_info.get('valid_signatures', 0) == 0:
                        logger.info(f"[DSS {report_type}] total_signatures=0 e valid_signatures=0 - file non firmato")
                        # Se X=0 e Y=0, NON dovrebbe esserci TOTAL_PASSED
                        if found_total_passed:
                            logger.warning(f"[DSS {report_type}] TOTAL_PASSED trovato ma total_signatures=0 e valid_signatures=0 - inconsistenza, ignoriamo TOTAL_PASSED")
                            found_total_passed = False
                            overall_valid = None
                    
                # Per DETAILED report, cerca informazioni più specifiche
                if report_type == "DETAILED":
                    # Cerca pattern aggiuntivi per DETAILED report
                    logger.debug(f"[DSS DETAILED] Cercando informazioni aggiuntive nel report dettagliato")
                    
            except Exception as e:
                logger.debug(f"Errore nell'estrazione di total/valid signatures: {e}")
            
            # Se TOTAL_PASSED è presente, verifica che tutte le firme siano valide
            # Se X < Y (valid_signatures < total_signatures), anche con TOTAL_PASSED, è non valido
            if found_total_passed and extracted_info:
                total_sig = extracted_info.get('total_signatures', 0)
                valid_sig = extracted_info.get('valid_signatures', 0)
                
                if total_sig == 0 and valid_sig == 0:
                    # Caso già gestito sopra: non firmato
                    overall_valid = None
                elif total_sig > 0 and valid_sig == total_sig:
                    # Tutte le firme sono valide
                    overall_valid = True
                    logger.info(f"[DSS {report_type}] TOTAL_PASSED confermato: {valid_sig} valid signatures out of {total_sig} total -> overall_valid=True")
                elif total_sig > 0 and valid_sig < total_sig:
                    # Alcune firme non sono valide, anche se TOTAL_PASSED è presente
                    overall_valid = False
                    logger.warning(f"[DSS {report_type}] TOTAL_PASSED presente ma {valid_sig} valid signatures < {total_sig} total -> overall_valid=False")
                else:
                    # Caso non previsto, usa TOTAL_PASSED come indicatore
                    overall_valid = True
                    logger.info(f"[DSS {report_type}] TOTAL_PASSED trovato, assumiamo overall_valid=True")
            
            # Se overall_valid è ancora None, non abbiamo trovato indicatori espliciti
            # In questo caso, restituiamo None per indicare che non possiamo determinarlo
            logger.info(f"[DSS {report_type}] Estrazione validità completata: overall_valid={overall_valid}, info={extracted_info}")
            return overall_valid, extracted_info if extracted_info else None
            
        except ImportError:
            logger.warning("PyMuPDF non disponibile, impossibile estrarre validità dal PDF")
            return False, None
        except Exception as e:
            logger.warning(f"Errore nell'estrazione della validità dal PDF DSS: {e}")
            return False, None


def main():
    """Funzione principale per test da riga di comando"""
    import argparse
    
    parser = argparse.ArgumentParser(description='DSS Batch Verifier per firme digitali')
    parser.add_argument('input_dir', help='Directory contenente i file da verificare')
    parser.add_argument('output_dir', help='Directory dove salvare i report')
    parser.add_argument('--server-url', default='http://localhost:8080', help='URL del server DSS')
    parser.add_argument('--recursive', action='store_true', help='Ricerca ricorsiva')
    parser.add_argument('--smart-retry', action='store_true', help='Retry intelligente')
    parser.add_argument('--convert-utc', action='store_true', help='Converti date UTC')
    parser.add_argument('--timezone-offset', type=int, help='Offset timezone in ore')
    parser.add_argument('--date', type=str, help='Data di verifica nel formato YYYY-MM-DD (default: data corrente)')
    parser.add_argument('--delay', type=float, default=1.0, help='Delay tra le richieste in secondi')
    parser.add_argument('--naming-pattern', default='validita-firma-digitale', help='Pattern per il naming dei file')
    parser.add_argument('--debug', action='store_true', help='Modalità debug')
    
    args = parser.parse_args()
    
    # Configura logging
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    # Parsing della data di verifica
    verification_date = None
    if args.date:
        try:
            verification_date = datetime.datetime.strptime(args.date, "%Y-%m-%d")
        except ValueError:
            print(f"Formato data non valido: {args.date}. Usa YYYY-MM-DD")
            sys.exit(1)
    
    # Crea il verificatore
    verifier = DSSBatchVerifier(
        server_url=args.server_url,
        debug_mode=args.debug,
        convert_utc_dates=args.convert_utc,
        timezone_offset=args.timezone_offset,
        verification_date=verification_date,
        delay_between_requests=args.delay,
        naming_pattern=args.naming_pattern
    )
    
    # Esegui la verifica
    results = verifier.verify_directory(
        args.input_dir,
        args.output_dir,
        recursive=args.recursive,
        smart_retry=args.smart_retry
    )
    
    # Stampa i risultati
    print(f"\nVerifica completata. Processati {len(results)} file.")
    
    success_count = sum(1 for r in results if r['success'])
    print(f"Successi: {success_count}")
    print(f"Errori: {len(results) - success_count}")


if __name__ == "__main__":
    main()
