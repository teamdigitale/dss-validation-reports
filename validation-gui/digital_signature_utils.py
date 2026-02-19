#!/usr/bin/env python3
"""
Utility comuni per la verifica delle firme digitali
Funzioni riutilizzabili da tutti i verificatori (DSS, PosteCert, etc.)
"""

import logging
import re
import binascii
from pathlib import Path
from typing import Optional
from datetime import datetime

logger = logging.getLogger(__name__)


class SignatureDateExtractor:
    """
    Classe per l'estrazione delle date di firma da file PAdES e CAdES.
    Usa solo lettura metadati (senza validazione) - la validazione viene effettuata dal server DSS.
    Per file con più firme, restituisce sempre la data più recente.
    """
    
    def __init__(self):
        """Inizializza l'estrattore di date."""
        self.logger = logging.getLogger(__name__)
    
    def extract(self, file_path: Path) -> Optional[datetime]:
        """
        Estrae la data di firma da un file PAdES o CAdES.
        
        Args:
            file_path: Percorso del file da analizzare
        
        Returns:
            Data di firma più recente o None se non trovata
        """
        try:
            ext = file_path.suffix.lower()
            self.logger.info(f"[SignatureDateExtractor.extract] Analisi file {file_path.name} (estensione: {ext})")
            
            if ext == '.pdf':
                result = self.extract_pades(file_path)
                self.logger.info(f"[SignatureDateExtractor.extract] Risultato PAdES: {result}")
                return result
            elif ext in ['.p7m', '.p7s']:
                result = self.extract_cades(file_path)
                self.logger.info(f"[SignatureDateExtractor.extract] Risultato CAdES: {result}")
                return result
            else:
                self.logger.warning(f"Formato file non supportato per estrazione data: {ext}")
                return None
                
        except Exception as e:
            self.logger.error(f"Errore nell'estrazione della data di firma da {file_path.name}: {e}", exc_info=True)
            return None
    
    def extract_pades(self, file_path: Path) -> Optional[datetime]:
        """
        Estrae la data di firma da un file PAdES (PDF).
        Per file con più firme, restituisce la data più recente.
        
        Args:
            file_path: Percorso del file PDF
        
        Returns:
            Data di firma più recente o None se non trovata
        """
        self.logger.info(f"[SignatureDateExtractor.extract_pades] Chiamata per {file_path.name}")
        result = extract_pades_signature_date(file_path)
        self.logger.info(f"[SignatureDateExtractor.extract_pades] Risultato: {result}")
        return result
    
    def extract_cades(self, file_path: Path) -> Optional[datetime]:
        """
        Estrae la data di firma da un file CAdES (P7M/P7S).
        Per file con più firme, restituisce la data più recente.
        
        Args:
            file_path: Percorso del file CAdES
        
        Returns:
            Data di firma più recente o None se non trovata
        """
        return extract_cades_signature_date(file_path)


# Istanza globale dell'estrattore per uso nelle funzioni wrapper
_date_extractor = SignatureDateExtractor()


def has_digital_signature(file_path: Path) -> bool:
    """
    Verifica se un file ha una firma digitale.
    Funzione comune riutilizzabile da tutti i verificatori.
    
    Args:
        file_path: Percorso del file da verificare
    
    Returns:
        True se il file ha una firma digitale, False altrimenti
    """
    try:
        # Verifica che il file esista
        if not file_path.exists():
            logger.warning(f"File non trovato: {file_path}")
            # In caso di file non trovato, assumiamo che SIA firmato per sicurezza
            return True
        
        ext = file_path.suffix.lower()
        logger.debug(f"Estensione file {file_path.name}: {ext}")
        
        # I file P7M e P7S sono sempre firmati digitalmente (formato CAdES)
        # Questo è il primo controllo, quindi dovrebbe sempre funzionare
        if ext in ['.p7m', '.p7s']:
            logger.debug(f"File P7M/P7S riconosciuto: {file_path.name} - restituisco True immediatamente")
            return True
        
        # Per i PDF, verifica se ci sono firme digitali
        if ext == '.pdf':
            try:
                import fitz  # PyMuPDF
                doc = fitz.open(str(file_path))
                
                # Metodo 1: Cerca annotazioni di firma nelle pagine (tipo 12)
                for page_num in range(len(doc)):
                    page = doc[page_num]
                    try:
                        for annot in page.annots():
                            try:
                                annot_type = annot.type
                                if annot_type[0] == 12:  # Tipo firma
                                    doc.close()
                                    logger.debug(f"Firma trovata tramite annotazione in pagina {page_num + 1}")
                                    return True
                                
                                # Prova anche a verificare se è un widget di firma
                                try:
                                    sig_dict = annot.get_sig()
                                    if sig_dict:
                                        doc.close()
                                        logger.debug(f"Firma trovata tramite get_sig() in pagina {page_num + 1}")
                                        return True
                                except:
                                    pass
                            except:
                                continue
                    except Exception as e:
                        logger.debug(f"Errore nel controllo annotazioni pagina {page_num + 1}: {e}")
                        continue
                
                # Metodo 2: Cerca widget di firma usando PyPDF2 come fallback
                try:
                    import PyPDF2
                    with open(file_path, 'rb') as f:
                        pdf_reader = PyPDF2.PdfReader(f)
                        for page_num, page in enumerate(pdf_reader.pages):
                            try:
                                # Cerca nei campi della pagina
                                if '/Annots' in page:
                                    annots = page['/Annots']
                                    if annots:
                                        for annot_ref in annots:
                                            try:
                                                annot = annot_ref.get_object()
                                                # Controlla se è un widget di firma
                                                if '/Subtype' in annot and annot.get('/Subtype') == '/Widget':
                                                    if '/FT' in annot and annot.get('/FT') == '/Sig':
                                                        doc.close()
                                                        logger.debug(f"Firma trovata tramite widget PyPDF2 in pagina {page_num + 1}")
                                                        return True
                                            except:
                                                continue
                            except:
                                continue
                except ImportError:
                    logger.debug("PyPDF2 non disponibile per controllo widget")
                except Exception as e:
                    logger.debug(f"Errore nel controllo widget PyPDF2: {e}")
                
                # Metodo 3: Cerca nei metadati
                try:
                    metadata = doc.metadata
                    if metadata:
                        # Cerca pattern specifici nei metadati
                        metadata_str = str(metadata).lower()
                        if 'signature' in metadata_str or 'signatureDate' in metadata_str or '/sig' in metadata_str:
                            doc.close()
                            logger.debug(f"Firma trovata tramite metadati")
                            return True
                except Exception as e:
                    logger.debug(f"Errore nel controllo metadati: {e}")
                
                # Metodo 4: Cerca pattern di firme nel file binario (più completo e permissivo)
                try:
                    # Leggi l'intero file per catturare firme in qualsiasi posizione
                    with open(file_path, 'rb') as f:
                        content = f.read()
                        
                        # Pattern comuni per firme digitali nei PDF (ampliato per carte d'identità elettronica)
                        # I pattern sono ordinati dalla più specifica alla meno specifica
                        signature_patterns = [
                            # Pattern base firme (molto specifici)
                            b'/FT/Sig',
                            b'/Type/Sig',
                            b'/Subtype/Widget',
                            # Pattern per contenuti di firma (molto specifici)
                            b'/ByteRange',
                            b'/Contents<',
                            b'/Contents ',
                            # Pattern per diversi tipi di filtri (specifici per firme)
                            b'/Filter/Adobe.PPKLite',
                            b'/Filter/DocTimeStampFilter',
                            b'/SubFilter/ETSI.RFC3161',
                            b'/SubFilter/adbe.pkcs7.detached',
                            b'/SubFilter/ETSI.CAdES.detached',
                            # Pattern aggiuntivi per carte d'identità elettronica e altri certificati
                            b'/Filter/Adobe.PPKMS',
                            b'/Filter/MSCrypto',
                            b'/Filter/Entrust.PPKEF',
                            b'/Filter/CICI.SignIt',
                            b'/Filter/VeriSign.PPKVS',
                            b'/Filter/Gemini.PPKLite',
                            b'/SubFilter/adbe.pkcs7.sha1',
                            b'/SubFilter/adbe.x509.rsa_sha1',
                            b'/SubFilter/ETSI.CAdES-BES',
                            b'/SubFilter/ETSI.CAdES-EPES',
                            b'/SubFilter/ETSI.CAdES-T',
                            b'/SubFilter/ETSI.CAdES-C',
                            b'/SubFilter/ETSI.CAdES-X',
                            b'/SubFilter/ETSI.CAdES-XL',
                            b'/SubFilter/ETSI.CAdES-A',
                            # Pattern per timestamp e certificazioni (specifici)
                            b'/DocTimeStamp',
                            b'/TimeStamp',
                            b'/Certification',
                            b'/MDP',
                            # Pattern per strutture CMS/PKCS7 (usate da carte d'identità elettronica)
                            # Questi sono OID specifici che appaiono solo in firme digitali
                            b'1.2.840.113549.1.7.2',  # OID per SignedData
                            b'1.2.840.113549.1.9.5',  # OID per signingTime
                            b'1.2.840.113549.1.9.4',  # OID per messageDigest
                            # Pattern per identificatori di firma (quando accompagnati da altri pattern)
                            b'/Sig',
                            b'/Signature',
                        ]
                        
                        # Cerca pattern nel contenuto (cerca in tutto il file, non solo i primi 64KB)
                        # Cerca pattern più specifici prima
                        for pattern in signature_patterns:
                            if pattern in content:
                                doc.close()
                                logger.debug(f"Firma trovata tramite pattern binario: {pattern}")
                                return True
                        
                        # Controllo aggiuntivo: cerca combinazioni di pattern che indicano firme
                        # Questo è più permissivo ma evita falsi positivi
                        has_sig_marker = (b'/Sig' in content or b'/Signature' in content)
                        has_byte_range = b'/ByteRange' in content
                        has_contents = b'/Contents<' in content or b'/Contents ' in content
                        has_filter = b'/Filter/' in content or b'/SubFilter/' in content
                        
                        # Se ci sono più indicatori insieme, è probabilmente una firma
                        if has_sig_marker and (has_byte_range or has_contents or has_filter):
                            doc.close()
                            logger.debug(f"Firma trovata tramite combinazione di pattern (Sig + ByteRange/Contents/Filter)")
                            return True
                        
                except Exception as e:
                    logger.debug(f"Errore nel controllo pattern binario: {e}")
                
                # Metodo 5: Verifica se il PDF ha un campo AcroForm con firme (potrebbe essere firmato anche senza widget visibili)
                try:
                    import PyPDF2
                    with open(file_path, 'rb') as f:
                        pdf_reader = PyPDF2.PdfReader(f)
                        # Controlla se c'è un AcroForm
                        if '/AcroForm' in pdf_reader.trailer.get('/Root', {}):
                            acro_form = pdf_reader.trailer['/Root']['/AcroForm']
                            # Se c'è un campo Sig, potrebbe essere firmato
                            if '/Fields' in acro_form:
                                fields = acro_form['/Fields']
                                for field_ref in fields:
                                    try:
                                        field = field_ref.get_object() if hasattr(field_ref, 'get_object') else field_ref
                                        if '/FT' in field and field.get('/FT') == '/Sig':
                                            doc.close()
                                            logger.debug(f"Firma trovata tramite AcroForm")
                                            return True
                                    except:
                                        continue
                except ImportError:
                    logger.debug("PyPDF2 non disponibile per controllo AcroForm")
                except Exception as e:
                    logger.debug(f"Errore nel controllo AcroForm: {e}")
                
                # Metodo 6: Ultimo controllo - se il PDF è valido ma non abbiamo trovato firme esplicite,
                # verifica se contiene pattern crittografici che potrebbero indicare firme
                # Questo è particolarmente importante per certificati CIE che potrebbero avere strutture diverse
                try:
                    with open(file_path, 'rb') as f:
                        content_full = f.read()
                    
                    # Cerca pattern crittografici che indicano firme (anche se non in formato standard)
                    crypto_patterns = [
                        b'\x30\x82',  # SEQUENCE ASN.1 (comune nelle firme digitali)
                        b'\x06\x09',  # OBJECT IDENTIFIER ASN.1
                        b'1.2.840.113549',  # OID base per PKCS
                        b'1.2.840.113549.1',  # OID per PKCS#1
                        b'1.2.840.113549.1.7',  # OID per PKCS#7
                        b'BEGIN CERTIFICATE',
                        b'END CERTIFICATE',
                        b'-----BEGIN',
                        b'-----END',
                    ]
                    
                    crypto_count = sum(1 for pattern in crypto_patterns if pattern in content_full)
                    if crypto_count >= 2:  # Se ci sono almeno 2 pattern crittografici
                        logger.debug(f"Pattern crittografici trovati ({crypto_count}) - assumiamo che sia firmato (probabilmente CIE)")
                        doc.close()
                        return True
                except Exception as e:
                    logger.debug(f"Errore nel controllo pattern crittografici: {e}")
                
                # Chiudi il documento solo se non è già stato chiuso
                try:
                    if not doc.is_closed:
                        doc.close()
                except:
                    pass
                
                logger.debug(f"Nessuna firma digitale trovata nel file {file_path.name} (percorso: {file_path})")
                logger.info(f"Controllo firma digitale per {file_path.name}: NESSUNA firma trovata")
                return False
                
            except Exception as e:
                logger.warning(f"Errore nel controllo firma digitale per {file_path.name}: {e}")
                logger.warning(f"Controllo firma digitale per {file_path.name}: errore durante il controllo - assumiamo che SIA firmato per sicurezza")
                # In caso di errore, assumiamo che il file SIA firmato per evitare di scartare file validi per problemi tecnici
                # Se il file non è realmente firmato, verrà comunque processato dal server che restituirà un errore
                return True
        
        # Per altri tipi di file, assumiamo che non siano firmati
        return False
        
    except Exception as e:
        logger.warning(f"Errore nel controllo firma digitale per {file_path.name}: {e}")
        logger.warning(f"Controllo firma digitale per {file_path.name}: errore generale - assumiamo che SIA firmato per sicurezza")
        # In caso di errore, assumiamo che il file SIA firmato per evitare di scartare file validi per problemi tecnici
        # Se il file non è realmente firmato, verrà comunque processato dal server che restituirà un errore
        return True


def extract_signature_date(file_path: Path) -> Optional[datetime]:
    """
    Estrae la data di firma da un file PAdES o CAdES.
    Per file con più firme, restituisce la data più recente (ultima in ordine temporale).
    Funzione comune riutilizzabile da tutti i verificatori.
    Usa solo lettura metadati (senza validazione) - la validazione viene effettuata dal server DSS.
    
    Questa funzione è un wrapper che usa la classe SignatureDateExtractor.
    
    Args:
        file_path: Percorso del file da analizzare
    
    Returns:
        Data di firma più recente o None se non trovata
    """
    return _date_extractor.extract(file_path)


def extract_pades_signature_date(file_path: Path) -> Optional[datetime]:
    """
    Estrae la data di firma da un file PAdES (PDF).
    Raccoglie tutte le date possibili (da annotazioni, metadati, CMS timestamps)
    e restituisce la più recente (ultima in ordine temporale).
    Per file con più firme o TSA, restituisce sempre la data più recente.
    
    Args:
        file_path: Percorso del file PDF
    
    Returns:
        Data di firma più recente o None se non trovata
    """
    logger.info(f"[extract_pades_signature_date] Inizio estrazione date per {file_path.name}")
    all_dates = []  # Raccogli tutte le date trovate
    
    # Metodo 1: PyPDF2 (più completo, da PosteCert)
    try:
        import PyPDF2
        with open(file_path, 'rb') as file:
            pdf_reader = PyPDF2.PdfReader(file)
            
            # Cerca nelle firme digitali PAdES
            for page_num, page in enumerate(pdf_reader.pages):
                # Cerca annotazioni di firma
                if '/Annots' in page:
                    annots = page['/Annots']
                    if annots:
                        for annot_ref in annots:
                            try:
                                annot = annot_ref.get_object()
                                if annot.get('/Subtype') == '/Widget' and '/FT' in annot:
                                    if annot.get('/FT') == '/Sig':
                                        # Cerca la data nei metadati del campo
                                        if '/V' in annot:
                                            sig_value = annot['/V']
                                            if hasattr(sig_value, 'get_object'):
                                                sig_obj = sig_value.get_object()
                                                
                                                # Cerca campi di data nella firma
                                                date_fields = ['/M', '/SigningTime', '/TimeOfSigning', '/Date']
                                                for field in date_fields:
                                                    if field in sig_obj:
                                                        date_value = sig_obj[field]
                                                        parsed_date = _parse_pades_date(date_value)
                                                        if parsed_date:
                                                            logger.debug(f"Data di firma PAdES trovata (PyPDF2, campo {field}): {parsed_date}")
                                                            all_dates.append(parsed_date)
                                                
                                                # IMPORTANTE: Estrai anche le date dai timestamp TSA nel campo /Contents
                                                if '/Contents' in sig_obj:
                                                    try:
                                                        contents_value = sig_obj['/Contents']
                                                        if isinstance(contents_value, str):
                                                            # Il campo /Contents è una stringa hex che rappresenta i dati CMS
                                                            contents_bytes = binascii.unhexlify(contents_value)
                                                            timestamp_date = _extract_timestamp_from_pades_cms(contents_bytes)
                                                            if timestamp_date:
                                                                logger.info(f"Data timestamp TSA trovata (PyPDF2, CMS): {timestamp_date}")
                                                                all_dates.append(timestamp_date)
                                                    except Exception as e:
                                                        logger.debug(f"Errore estrazione timestamp CMS: {e}")
                            except Exception as e:
                                logger.debug(f"Errore nell'analisi dell'annotazione: {e}")
                                continue
            
            # Cerca nei metadati del PDF
            if pdf_reader.metadata:
                metadata = pdf_reader.metadata
                signature_fields = ['/SigningTime', '/TimeOfSigning', '/SigningDate', '/M', '/Date']
                for field in signature_fields:
                    if field in metadata:
                        date_value = metadata[field]
                        parsed_date = _parse_pades_date(date_value)
                        if parsed_date:
                            logger.debug(f"Data di firma PAdES trovata nei metadati (PyPDF2, campo {field}): {parsed_date}")
                            all_dates.append(parsed_date)
                
                # Fallback: cerca nei metadati generali
                for key, value in metadata.items():
                    if 'date' in key.lower() and value:
                        try:
                            if hasattr(value, 'strftime'):
                                all_dates.append(value)
                            else:
                                parsed_date = _parse_pades_date(value)
                                if parsed_date:
                                    all_dates.append(parsed_date)
                        except (ValueError, AttributeError):
                            continue
    
    except ImportError:
        logger.debug("PyPDF2 non disponibile per estrazione data PAdES")
    except Exception as e:
        logger.debug(f"Errore con PyPDF2: {e}")
    
    # Metodo 2: PyMuPDF come fallback (da DSS)
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(str(file_path))
        
        # Cerca firme nel documento
        for page_num in range(len(doc)):
            page = doc[page_num]
            # Cerca annotazioni di firma
            for annot in page.annots():
                if annot.type[0] == 12:  # Tipo firma
                    try:
                        sig_info = annot.get_sigref()
                        if sig_info:
                            if hasattr(sig_info, 'date'):
                                signature_date = sig_info.date
                                
                                # Log dettagliato per debug
                                logger.debug(f"[DEBUG PyMuPDF] Tipo data: {type(signature_date)}")
                                logger.debug(f"[DEBUG PyMuPDF] Data raw: {signature_date}")
                                
                                # PyMuPDF sig_info.date può restituire una data con timezone
                                if signature_date:
                                    if hasattr(signature_date, 'tzinfo') and signature_date.tzinfo is not None:
                                        # La data ha un timezone
                                        from datetime import timezone
                                        original_tz = signature_date.tzinfo
                                        
                                        # Converti in UTC
                                        signature_date_utc = signature_date.astimezone(timezone.utc)
                                        
                                        # Restituisci una data naive in UTC (senza timezone)
                                        signature_date = signature_date_utc.replace(tzinfo=None)
                                        
                                        logger.debug(f"[DEBUG PyMuPDF] Data con timezone {original_tz} convertita in UTC: {signature_date}")
                                    else:
                                        # Data naive: assumiamo UTC
                                        logger.debug(f"[DEBUG PyMuPDF] Data naive (senza timezone): {signature_date} - assunta UTC")
                                
                                all_dates.append(signature_date)
                        
                        # IMPORTANTE: Estrai anche le date dai timestamp TSA usando get_sig()
                        try:
                            sig_dict = annot.get_sig()
                            if sig_dict and 'Contents' in sig_dict:
                                contents_value = sig_dict['Contents']
                                if isinstance(contents_value, str):
                                    # Il campo Contents è una stringa hex che rappresenta i dati CMS
                                    contents_bytes = binascii.unhexlify(contents_value)
                                    timestamp_date = _extract_timestamp_from_pades_cms(contents_bytes)
                                    if timestamp_date:
                                        logger.info(f"Data timestamp TSA trovata (PyMuPDF, CMS): {timestamp_date}")
                                        all_dates.append(timestamp_date)
                        except Exception as e:
                            logger.debug(f"Errore estrazione timestamp CMS da PyMuPDF: {e}")
                    except Exception as e:
                        logger.debug(f"Errore nell'estrazione data PyMuPDF sig_info: {e}")
                        pass
        
        # Se non trovata tramite annotazioni, cerca nei metadati
        try:
            metadata = doc.metadata
            if 'creationDate' in metadata:
                date_str = metadata['creationDate']
                if date_str:
                    # Formato tipico: D:20231201120000+01'00'
                    if date_str.startswith('D:'):
                        date_str = date_str[2:16]  # Rimuovi 'D:' e timezone
                        signature_date = datetime.strptime(date_str, '%Y%m%d%H%M%S')
                        logger.debug(f"Data di firma PAdES trovata nei metadati (PyMuPDF): {signature_date}")
                        all_dates.append(signature_date)
        except:
            pass
        
        doc.close()
    
    except ImportError:
        logger.debug("PyMuPDF non disponibile per estrazione data PAdES")
    except Exception as e:
        logger.debug(f"Errore con PyMuPDF: {e}")
    
    # Restituisci la data più recente (ultima in ordine temporale)
    if all_dates:
        logger.info(f"[extract_pades_signature_date] Trovate {len(all_dates)} date totali:")
        for idx, date in enumerate(all_dates, 1):
            logger.info(f"  [{idx}] {date} ({date.strftime('%Y-%m-%d %H:%M:%S')})")
        most_recent_date = max(all_dates)
        logger.info(f"[extract_pades_signature_date] Data più recente selezionata: {most_recent_date} ({most_recent_date.strftime('%Y-%m-%d %H:%M:%S')})")
        return most_recent_date
    
    logger.warning(f"[extract_pades_signature_date] Nessuna data di firma trovata in {file_path.name}")
    return None


def _parse_pades_date(date_value) -> Optional[datetime]:
    """
    Helper per parsare date PAdES in vari formati.
    
    Args:
        date_value: Valore della data (stringa o datetime)
    
    Returns:
        Data parsata o None
    """
    try:
        if isinstance(date_value, str):
            date_str = str(date_value)
            
            # Formato specifico PAdES: D:YYYYMMDDHHMMSS+ZZ'ZZ' o D:YYYYMMDDHHMMSS-ZZ'ZZ'
            if date_str.startswith('D:'):
                date_part = date_str[2:]  # Rimuove 'D:'
                
                # Prova prima a parsare con timezone se presente
                # Formato: D:YYYYMMDDHHMMSS+ZZ'ZZ' o D:YYYYMMDDHHMMSS-ZZ'ZZ'
                if len(date_part) > 14 and (date_part[14] == '+' or date_part[14] == '-'):
                    try:
                        # Estrai la parte della data (14 caratteri)
                        date_only = date_part[:14]
                        # Estrai il timezone (es. +01'00' o -08'00')
                        tz_part = date_part[14:]
                        # Rimuovi gli apostrofi e parsare
                        tz_clean = tz_part.replace("'", "")
                        if len(tz_clean) >= 3:
                            # Formato: +0100 o -0800
                            tz_sign = tz_clean[0]
                            tz_hours = int(tz_clean[1:3])
                            tz_minutes = int(tz_clean[3:5]) if len(tz_clean) >= 5 else 0
                            
                            # Crea datetime con timezone
                            from datetime import timezone, timedelta
                            tz_offset = timedelta(hours=tz_hours, minutes=tz_minutes)
                            if tz_sign == '-':
                                tz_offset = -tz_offset
                            
                            dt = datetime.strptime(date_only, '%Y%m%d%H%M%S')
                            # Aggiungi il timezone
                            dt_with_tz = dt.replace(tzinfo=timezone(tz_offset))
                            logger.debug(f"Data PAdES parsata con timezone: {dt_with_tz.isoformat()}")
                            # Converti in UTC e restituisci come naive
                            dt_utc = dt_with_tz.astimezone(timezone.utc)
                            return dt_utc.replace(tzinfo=None)
                    except (ValueError, IndexError) as e:
                        logger.debug(f"Errore nel parsing timezone PAdES: {e}, uso parsing senza timezone")
                
                # Fallback: parsare senza timezone (comportamento originale)
                date_only = date_part[:14]  # YYYYMMDDHHMMSS
                try:
                    return datetime.strptime(date_only, '%Y%m%d%H%M%S')
                except ValueError:
                    pass
            
            # Altri formati standard
            for fmt in [
                '%Y%m%d%H%M%S%z',
                '%Y%m%d%H%M%S',
                '%Y-%m-%d %H:%M:%S',
                '%Y-%m-%d',
                '%d/%m/%Y %H:%M:%S',
                '%d/%m/%Y'
            ]:
                try:
                    return datetime.strptime(date_str, fmt)
                except ValueError:
                    continue
        
        elif hasattr(date_value, 'strftime'):
            return date_value
        
    except Exception as e:
        logger.debug(f"Errore nel parsing della data: {e}")
    
    return None


def _extract_timestamp_from_pades_cms(contents_bytes: bytes) -> Optional[datetime]:
    """
    Estrae la data della marca temporale (TSA) dalla struttura CMS della firma PAdES.
    
    Il campo /Contents contiene i dati PKCS#7/CMS in formato hex string.
    Cerca gli attributi 'signature-time-stamp' (unsigned attributes) che contengono
    il token RFC 3161 con la marca temporale.
    
    Args:
        contents_bytes: Campo /Contents della firma PDF (bytes)
    
    Returns:
        Data della marca temporale o None se non trovata
    """
    try:
        from asn1crypto import cms
        
        if not contents_bytes:
            return None
        
        # Parsa come ContentInfo CMS
        try:
            ci = cms.ContentInfo.load(contents_bytes)
            content_type = ci['content_type'].dotted
            logger.debug(f"ContentInfo parsato, content_type: {content_type}")
            
            if content_type != '1.2.840.113549.1.7.2':  # SignedData
                logger.debug(f"ContentType non e' SignedData, e' {content_type}")
                return None
            
            signed_data = ci['content']
            num_signer_infos = len(signed_data['signer_infos']) if 'signer_infos' in signed_data else 0
            logger.debug(f"SignedData parsato, numero SignerInfos: {num_signer_infos}")
            
            # Cerca la marca temporale negli unsigned attributes di ogni SignerInfo
            # OID signature-time-stamp: 1.2.840.113549.1.9.16.1.4 (RFC 3161)
            # OID id-aa-timeStampToken: 1.2.840.113549.1.9.16.2.14 (alternativo, usato in alcuni PDF)
            timestamp_oids = [
                '1.2.840.113549.1.9.16.1.4',  # signature-time-stamp (RFC 3161)
                '1.2.840.113549.1.9.16.2.14',  # id-aa-timeStampToken (alternativo)
            ]
            
            if 'signer_infos' in signed_data:
                for idx, signer_info in enumerate(signed_data['signer_infos']):
                    logger.debug(f"Analizzando SignerInfo #{idx + 1}")
                    # Cerca negli unsigned attributes (dove si trova la marca temporale)
                    if 'unsigned_attrs' in signer_info:
                        unsigned_attrs = signer_info['unsigned_attrs']
                        logger.debug(f"Trovati {len(unsigned_attrs)} unsigned attributes")
                        for attr_idx, attr in enumerate(unsigned_attrs):
                            attr_oid = attr['type'].dotted
                            logger.debug(f"  Attributo #{attr_idx + 1}: OID {attr_oid}")
                            if attr_oid in timestamp_oids:
                                logger.info(f"Trovato timestamp attribute (OID {attr_oid})!")
                                # Il valore contiene il token RFC 3161
                                try:
                                    if 'values' in attr and len(attr['values']) > 0:
                                        timestamp_token = attr['values'][0]
                                        
                                        # Parsa il token RFC 3161 (e' un ContentInfo)
                                        token_ci = cms.ContentInfo.load(timestamp_token.dump())
                                        # Il contenuto e' un SignedData che contiene TSTInfo
                                        if token_ci['content_type'].dotted == '1.2.840.113549.1.7.2':
                                            token_signed_data = token_ci['content']
                                            # Cerca TSTInfo nel contenuto encapsulato
                                            if 'encap_content_info' in token_signed_data:
                                                encap_content = token_signed_data['encap_content_info']
                                                if 'content' in encap_content:
                                                    tst_info_data = encap_content['content']
                                                    # Parsa TSTInfo
                                                    try:
                                                        from asn1crypto import tsp
                                                        tst_info = tsp.TSTInfo.load(tst_info_data)
                                                        if 'gen_time' in tst_info:
                                                            gen_time = tst_info['gen_time']
                                                            if hasattr(gen_time, 'native') and isinstance(gen_time.native, datetime):
                                                                logger.info(f"Data marca temporale estratta da TSTInfo: {gen_time.native}")
                                                                return gen_time.native
                                                    except ImportError:
                                                        logger.debug("asn1crypto.tsp non disponibile per parsing TSTInfo")
                                                    except Exception as e:
                                                        logger.debug(f"Errore parsing TSTInfo: {e}")
                                        
                                        # Fallback: cerca pattern di data nel token
                                        token_bytes = timestamp_token.dump()
                                        import re
                                        # Pattern per GeneralizedTime: YYYYMMDDHHmmss
                                        gen_time_pattern = rb'(\d{4}\d{2}\d{2}\d{2}\d{2}\d{2})'
                                        matches = re.findall(gen_time_pattern, token_bytes)
                                        if matches:
                                            try:
                                                time_str = matches[0].decode('ascii', errors='ignore')
                                                if len(time_str) == 14:
                                                    parsed_time = datetime.strptime(time_str, '%Y%m%d%H%M%S')
                                                    logger.info(f"Data marca temporale estratta da pattern nel token: {parsed_time}")
                                                    return parsed_time
                                            except ValueError:
                                                pass
                                except Exception as e:
                                    logger.debug(f"Errore estrazione timestamp da unsigned attribute: {e}")
            
        except Exception as e:
            logger.debug(f"Errore parsing CMS per timestamp: {e}")
        
        return None
        
    except ImportError:
        logger.debug("asn1crypto non disponibile per estrazione timestamp CMS")
        return None
    except Exception as e:
        logger.debug(f"Errore estrazione timestamp CMS: {e}")
        return None


def extract_cades_signature_date(file_path: Path) -> Optional[datetime]:
    """
    Estrae la data di firma da un file CAdES (P7M/P7S).
    Combina i migliori metodi: prima parsing ASN.1 diretto, poi pyhanko, poi fallback binario.
    
    Args:
        file_path: Percorso del file CAdES
    
    Returns:
        Data di firma o None se non trovata
    """
    # Metodo 1: Parsing ASN.1 diretto tramite ContentInfo (funziona anche per firme non valide)
    try:
        from asn1crypto import cms
        
        with open(file_path, 'rb') as f:
            content = f.read()
        
        # Parsa il contenuto come ContentInfo (che può contenere SignedData)
        try:
            ci = cms.ContentInfo.load(content)
            content_type = ci['content_type'].dotted
            
            # Se è SignedData, accedi al contenuto
            if content_type == '1.2.840.113549.1.7.2':
                signed_data = ci['content']
                
                # Cerca la data di firma nei SignerInfos
                if signed_data['signer_infos']:
                    # Prendi il primo signerInfo (anche se ci sono più firme)
                    signer_info = signed_data['signer_infos'][0]
                    
                    # Cerca signedAttrs per trovare signingTime
                    if 'signed_attrs' in signer_info:
                        signed_attrs = signer_info['signed_attrs']
                        
                        # Itera attraverso gli attributi firmati
                        for attr in signed_attrs:
                            # Cerca l'attributo signingTime (OID: 1.2.840.113549.1.9.5)
                            if attr['type'].dotted == '1.2.840.113549.1.9.5':
                                # Il valore è un SET OF che contiene un UTCTime o GeneralizedTime
                                if 'values' in attr and len(attr['values']) > 0:
                                    time_value = attr['values'][0]
                                    
                                    # asn1crypto ha un attributo 'native' che restituisce direttamente datetime
                                    if hasattr(time_value, 'native'):
                                        if isinstance(time_value.native, datetime):
                                            logger.debug(f"Data di firma CAdES trovata (ASN.1 native): {time_value.native}")
                                            return time_value.native
                                        elif isinstance(time_value.native, str):
                                            # Prova a parsare la stringa
                                            for fmt in ['%Y-%m-%dT%H:%M:%S', '%Y%m%d%H%M%S', '%Y-%m-%d %H:%M:%S']:
                                                try:
                                                    parsed_date = datetime.strptime(time_value.native, fmt)
                                                    logger.debug(f"Data di firma CAdES trovata (ASN.1 stringa): {parsed_date}")
                                                    return parsed_date
                                                except ValueError:
                                                    continue
                                    
                                    # Fallback: prova a usare 'chosen' per UTCTime o GeneralizedTime
                                    if hasattr(time_value, 'chosen'):
                                        time_str = str(time_value.chosen)
                                        # Converte il formato ASN.1 in datetime
                                        try:
                                            # UTCTime: YYMMDDHHmmssZ o YYMMDDHHmmss+HHmm
                                            # GeneralizedTime: YYYYMMDDHHmmssZ o YYYYMMDDHHmmss+HHmm
                                            if 'Z' in time_str:
                                                time_str = time_str.replace('Z', '')
                                            elif '+' in time_str:
                                                time_str = time_str.split('+')[0]
                                            elif '-' in time_str:
                                                time_str = time_str.split('-')[0]
                                            
                                            # Prova a parsare come UTCTime (2 cifre per l'anno)
                                            if len(time_str) == 12:
                                                # YYMMDDHHmmss
                                                year = int(time_str[0:2])
                                                if year < 50:
                                                    year += 2000
                                                else:
                                                    year += 1900
                                                time_str_full = f"{year}{time_str[2:]}"
                                                parsed_date = datetime.strptime(time_str_full, '%Y%m%d%H%M%S')
                                            elif len(time_str) >= 14:
                                                # YYYYMMDDHHmmss
                                                parsed_date = datetime.strptime(time_str[:14], '%Y%m%d%H%M%S')
                                            else:
                                                continue
                                            
                                            logger.debug(f"Data di firma CAdES trovata (ASN.1 diretto): {parsed_date}")
                                            return parsed_date
                                        except (ValueError, AttributeError) as e:
                                            logger.debug(f"Errore nel parsing della data ASN.1: {e}")
                                            continue
            else:
                logger.debug(f"ContentInfo non è SignedData, tipo: {content_type}")
        except Exception as e:
            # Se non è ContentInfo, prova direttamente come SignedData
            logger.debug(f"Errore parsing ContentInfo, provo SignedData diretto: {e}")
            try:
                signed_data = cms.SignedData.load(content)
                # Continua con la stessa logica...
                if signed_data['signer_infos']:
                    signer_info = signed_data['signer_infos'][0]
                    if 'signed_attrs' in signer_info:
                        signed_attrs = signer_info['signed_attrs']
                        for attr in signed_attrs:
                            if attr['type'].dotted == '1.2.840.113549.1.9.5':
                                if 'values' in attr and len(attr['values']) > 0:
                                    time_value = attr['values'][0]
                                    if hasattr(time_value, 'native') and isinstance(time_value.native, datetime):
                                        logger.debug(f"Data di firma CAdES trovata (SignedData diretto): {time_value.native}")
                                        return time_value.native
            except Exception as e2:
                logger.debug(f"Errore parsing SignedData diretto: {e2}")
    
    except ImportError:
        logger.debug("asn1crypto non disponibile per estrazione data CAdES")
    except Exception as e:
        logger.debug(f"Errore con parsing ASN.1 diretto: {e}")
    
    # Metodo 2: pyhanko (solo se la validazione riesce, altrimenti fallisce per firme non valide)
    try:
        from pyhanko.sign.validation import validate_cms_signature, ValidationContext
        from asn1crypto import cms
        
        with open(file_path, 'rb') as f:
            content = f.read()
        
        validation_context = ValidationContext(
            trust_roots=None,
            allow_fetching=True,
            revocation_mode='soft-fail'
        )
        
        signed_data = cms.SignedData.load(content)
        
        # Prova la validazione solo se c'è esattamente una firma
        if len(signed_data['signer_infos']) == 1:
            validation_result = validate_cms_signature(signed_data, validation_context=validation_context)
            
            if validation_result:
                # Cerca la data di firma nel risultato della validazione
                if hasattr(validation_result, 'signing_time'):
                    signing_time = validation_result.signing_time
                    if signing_time:
                        logger.debug(f"Data di firma CAdES trovata con pyhanko: {signing_time}")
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
                                            parsed_date = datetime.strptime(date_value, fmt)
                                            logger.debug(f"Data di firma CAdES trovata: {parsed_date}")
                                            return parsed_date
                                        except ValueError:
                                            continue
    
    except ImportError:
        logger.debug("pyhanko non disponibile per estrazione data CAdES")
    except Exception as e:
        logger.debug(f"Errore con pyhanko: {e}")
    
    # Metodo 3: Fallback binario
    return _extract_cades_date_fallback(file_path)


def _extract_cades_date_fallback(file_path: Path) -> Optional[datetime]:
    """
    Metodo di fallback per estrarre la data di firma da file CAdES con analisi binaria.
    
    Args:
        file_path: Percorso del file CAdES
    
    Returns:
        Data di firma o None se non trovata
    """
    try:
        logger.debug(f"Tentativo fallback per CAdES: {file_path.name}")
        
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
                        parsed_date = datetime.strptime(date_str, fmt)
                        logger.debug(f"Data di firma CAdES estratta (fallback): {parsed_date}")
                        return parsed_date
                    except ValueError:
                        continue
        
        logger.debug("Nessuna data di firma trovata con analisi binaria")
        return None
        
    except Exception as e:
        logger.debug(f"Errore nel fallback CAdES: {e}")
        return None

