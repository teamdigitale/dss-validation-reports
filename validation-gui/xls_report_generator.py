#!/usr/bin/env python3
"""
Generatore di report XLS per i risultati della validazione firme digitali

Questo modulo fornisce funzioni per generare report Excel (XLSX) con i risultati
delle validazioni per entrambi i verificatori (DSS e PosteCert).
"""

import logging
import os
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


def generate_xls_report(results: List[Dict[str, Any]], output_dir: str, 
                       report_filename: Optional[str] = None) -> str:
    """
    Genera un report Excel (XLSX) con i risultati della validazione.
    
    Include solo i file per i quali è disponibile un report scaricato.
    
    Colonne del report:
    - Path del file
    - Nome file
    - Esito (valido/non valido)
    - Link al report scaricato
    
    Args:
        results: Lista dei risultati della validazione
        output_dir: Directory dove salvare il report XLS
        report_filename: Nome del file di report (opzionale, genera automaticamente se None)
        
    Returns:
        Percorso del file XLS generato
    """
    try:
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment
            from openpyxl.utils import get_column_letter
        except ImportError:
            logger.error("openpyxl non è installato. Installare con: pip install openpyxl")
            raise ImportError("openpyxl è richiesto per generare report XLS")
        
        # Crea la directory di output se non esiste
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        # Genera il nome del file se non specificato
        if not report_filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            report_filename = f"report_validazione_{timestamp}.xlsx"
        
        # Assicurati che il nome del file finisca con .xlsx
        if not report_filename.endswith('.xlsx'):
            report_filename += '.xlsx'
        
        report_path = output_path / report_filename
        
        # Filtra solo i risultati che hanno un report scaricato
        filtered_results = [
            r for r in results 
            if r.get('downloaded_file') and r.get('success', False)
        ]
        
        if not filtered_results:
            logger.warning("Nessun risultato con report scaricato trovato per il report XLS")
            # Crea comunque un file vuoto con solo l'header
            wb = Workbook()
            ws = wb.active
            ws.title = "Report Validazione"
            
            # Intestazioni colonne
            headers = ['Path File', 'Nome File', 'Esito', 'Link Report']
            for col_num, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_num)
                cell.value = header
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")
            
            wb.save(str(report_path))
            logger.info(f"Report XLS vuoto creato: {report_path}")
            return str(report_path)
        
        # Crea un nuovo workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Report Validazione"
        
        # Intestazioni colonne
        headers = ['Path File', 'Nome File', 'Esito', 'Link Report']
        for col_num, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_num)
            cell.value = header
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
            cell.alignment = Alignment(horizontal="center", vertical="center")
        
        # Funzione helper per convertire path in path relativo rispetto al file Excel
        def get_relative_path(path_str, xls_dir, is_file_path=False):
            """
            Converte un percorso in path relativo rispetto alla directory del file Excel.
            
            Args:
                path_str: Percorso del file (può essere assoluto o relativo)
                xls_dir: Directory del file Excel (Path object)
                is_file_path: Se True, è il path del file originale (evita resolve per OneDrive)
            
            Returns:
                Path relativo come stringa (con slash) o None se errore
            """
            if not path_str:
                return None
            try:
                # Converti in Path
                path = Path(path_str)
                
                # Se è già relativo, prova a risolverlo
                if not path.is_absolute():
                    # Path relativo - prova a risolverlo rispetto alla directory del file Excel
                    resolved_path = (xls_dir / path)
                    if resolved_path.exists():
                        # Usa absolute() invece di resolve() per evitare link simbolici (OneDrive)
                        abs_path = resolved_path.absolute()
                    else:
                        # Se non esiste, prova a risolvere rispetto alla directory corrente
                        abs_path = path.absolute()
                else:
                    # Path assoluto
                    # Per i file originali, evita resolve() che segue i link simbolici di OneDrive
                    # Usa absolute() che mantiene il path originale
                    if is_file_path:
                        # Per i file originali, prova a evitare OneDrive
                        # Se il path contiene "OneDrive", non usare resolve()
                        if "OneDrive" in str(path):
                            # Usa il path originale senza risolvere i link simbolici
                            abs_path = path
                        else:
                            abs_path = path.absolute()
                    else:
                        # Per i report, usa resolve() normalmente
                        abs_path = path.resolve()
                
                # Calcola path relativo dalla directory del file Excel al file
                # Usa absolute() anche per xls_dir per evitare problemi con OneDrive
                abs_xls_dir = xls_dir.absolute()
                
                # Se il file esiste, prova a calcolare il relativo
                if abs_path.exists() or not is_file_path:
                    try:
                        # Per i path assoluti, usa resolve() per ottenere il path canonico
                        # ma solo se non è un file originale (per evitare OneDrive)
                        if is_file_path and "OneDrive" in str(path):
                            # Per OneDrive, calcola il relativo direttamente dal path originale
                            # senza risolvere i link simbolici
                            try:
                                # Prova a vedere se il path è relativo alla directory xls
                                if str(abs_path).startswith(str(abs_xls_dir)):
                                    # Calcola il relativo manualmente
                                    rel_str = str(abs_path)[len(str(abs_xls_dir)):]
                                    if rel_str.startswith(os.sep) or rel_str.startswith('/'):
                                        rel_str = rel_str[1:]
                                    return rel_str.replace('\\', '/')
                            except:
                                pass
                        
                        # Calcola il relativo usando relative_to
                        relative_path = abs_path.relative_to(abs_xls_dir)
                        # Converte in formato con slash (Windows-friendly)
                        return str(relative_path).replace('\\', '/')
                    except ValueError:
                        # Se i path non sono sulla stessa root, prova ancora con il path originale
                        # Calcola manualmente il relativo se possibile
                        try:
                            abs_path_str = str(abs_path)
                            abs_xls_dir_str = str(abs_xls_dir)
                            if abs_path_str.startswith(abs_xls_dir_str):
                                rel_str = abs_path_str[len(abs_xls_dir_str):]
                                if rel_str.startswith(os.sep) or rel_str.startswith('/'):
                                    rel_str = rel_str[1:]
                                return rel_str.replace('\\', '/')
                        except:
                            pass
                        logger.debug(f"Path non relativo alla directory Excel: {abs_path}")
                        return None
                else:
                    # File non esiste, ma se è già relativo usa quello
                    if not path.is_absolute():
                        return str(path).replace('\\', '/')
                    return None
            except Exception as e:
                logger.debug(f"Errore nella conversione del path: {e}")
                return None
        
        # Directory del file Excel (per calcolare path relativi)
        xls_dir = report_path.parent
        
        # Popola i dati
        for row_num, result in enumerate(filtered_results, 2):
            file_path = result.get('file_path', '')
            file_name = Path(file_path).name if file_path else ''
            
            # Determina l'esito
            validation_status = result.get('validation_status', '')
            verification_result = result.get('verification_result', {})
            
            # Per DSS: controlla total_signatures e valid_signatures per distinguere tra "NON FIRMATO" e "NON VALIDO"
            # La logica è basata sul pattern "X valid signatures, out of Y"
            # Se X=0 e Y=0, allora il file non è firmato
            if verification_result and isinstance(verification_result, dict):
                total_sig = verification_result.get('total_signatures', 0)
                valid_sig = verification_result.get('valid_signatures', 0)
                
                # IMPORTANTE: Se total_signatures = 0 E valid_signatures = 0, il file non ha firme digitali -> "NON FIRMATO"
                # Questo corrisponde al pattern "0 valid signatures, out of 0" nel report PDF
                if total_sig == 0 and valid_sig == 0:
                    esito = 'non firmato'
                elif 'overall_valid' in verification_result:
                    overall_valid = verification_result.get('overall_valid', False)
                    esito = 'valido' if overall_valid else 'non valido'
                else:
                    # Fallback: usa validation_status
                    if validation_status == 'Firma valida':
                        esito = 'valido'
                    elif validation_status == 'Firma non valida':
                        esito = 'non valido'
                    elif validation_status == 'File non firmato':
                        esito = 'non firmato'
                    else:
                        esito = 'non valido'  # Default conservativo
            # Per PosteCert e altri: usa validation_status
            elif validation_status == 'Firma valida':
                esito = 'valido'
            elif validation_status == 'Firma non valida':
                esito = 'non valido'
            elif validation_status == 'File non firmato':
                esito = 'non firmato'
            else:
                # Fallback: analizza validation_status
                if 'valida' in validation_status.lower() and 'non' not in validation_status.lower():
                    esito = 'valido'
                elif 'non firmato' in validation_status.lower() or validation_status == 'File non firmato':
                    esito = 'non firmato'
                elif 'non valida' in validation_status.lower() or 'errore' in validation_status.lower():
                    esito = 'non valido'
                else:
                    esito = 'non valido'  # Default conservativo
            
            downloaded_file = result.get('downloaded_file', '')
            
            # I report potrebbero essere stati spostati dalla cartella temporanea alla directory finale
            # Il file XLS è nella root della cartella di output, quindi i report devono essere relativi a quella
            if downloaded_file:
                downloaded_path = Path(downloaded_file)
                
                # Se il path contiene "temp_output", estrai il path relativo senza "temp_output"
                if "temp_output" in str(downloaded_path):
                    try:
                        # Trova l'indice di temp_output nel path
                        parts = downloaded_path.parts
                        if "temp_output" in parts:
                            temp_idx = parts.index("temp_output")
                            # Prendi tutto dopo temp_output (questo è il path relativo dalla root)
                            relative_from_temp = Path(*parts[temp_idx + 1:])
                            
                            # Il file dovrebbe essere nella directory finale (xls_dir) con la stessa struttura
                            # quindi il path relativo è semplicemente quello dopo temp_output
                            final_report_path = xls_dir / relative_from_temp
                            
                            # Se il file esiste nella directory finale, usalo
                            if final_report_path.exists():
                                downloaded_file = str(final_report_path)
                            else:
                                # Se non esiste, usa comunque il path relativo (senza temp_output)
                                # perché il file potrebbe essere stato spostato
                                downloaded_file = str(relative_from_temp)
                        else:
                            # Se temp_output è nel path ma non nelle parts, prova a rimuoverlo manualmente
                            path_str = str(downloaded_path)
                            if "temp_output" in path_str:
                                # Sostituisci temp_output/ con niente
                                path_str = path_str.replace("temp_output/", "").replace("temp_output\\", "")
                                # Costruisci il path nella directory finale
                                final_report_path = xls_dir / Path(path_str)
                                if final_report_path.exists():
                                    downloaded_file = str(final_report_path)
                                else:
                                    # Usa il path relativo senza temp_output
                                    downloaded_file = path_str
                    except (ValueError, IndexError, Exception) as e:
                        logger.debug(f"Errore nel calcolo del path relativo per report: {e}")
                        # Se non riesco a calcolarlo, prova a vedere se è già nella directory finale
                        if not downloaded_path.exists():
                            # Se non esiste, prova nella directory finale
                            report_name = downloaded_path.name
                            final_report_path = xls_dir / report_name
                            if final_report_path.exists():
                                downloaded_file = str(final_report_path)
            
            # Converti path in relativi rispetto al file Excel
            # Per i file originali, evita resolve() che segue i link simbolici di OneDrive
            file_path_rel = get_relative_path(file_path, xls_dir, is_file_path=True)
            # Per i report, usa la stessa logica dei file originali per gestire OneDrive
            report_path_rel = get_relative_path(downloaded_file, xls_dir, is_file_path=True)
            
            # Se non riesco a calcolare il relativo, usa solo il nome file
            display_file_path = file_path_rel if file_path_rel else (Path(file_path).name if file_path else '')
            display_report_path = report_path_rel if report_path_rel else (Path(downloaded_file).name if downloaded_file else '')
            
            # Aggiungi i dati alla riga con iperlink
            # Colonna 1: Path File (path relativo con iperlink)
            path_cell = ws.cell(row=row_num, column=1, value=display_file_path)
            if file_path_rel:
                # Usa iperlink relativo come stringa (come nell'esempio)
                path_cell.hyperlink = file_path_rel
                path_cell.font = Font(color="0000FF", underline="single")
            
            # Colonna 2: Nome File (solo testo)
            ws.cell(row=row_num, column=2, value=file_name)
            
            # Colonna 3: Esito (con colorazione)
            esito_cell = ws.cell(row=row_num, column=3, value=esito)
            
            # Colonna 4: Link Report (path relativo con iperlink)
            report_cell = ws.cell(row=row_num, column=4, value=display_report_path)
            if report_path_rel:
                # Usa iperlink relativo come stringa (come nell'esempio)
                report_cell.hyperlink = report_path_rel
                report_cell.font = Font(color="0000FF", underline="single")
            
            # Colora la cella dell'esito
            if esito == 'valido':
                esito_cell.fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
                esito_cell.font = Font(color="006100", bold=True)
            elif esito == 'non firmato':
                # Colore giallo/arancione per file non firmati
                esito_cell.fill = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
                esito_cell.font = Font(color="9C5700", bold=True)
            else:  # non valido
                esito_cell.fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
                esito_cell.font = Font(color="9C0006", bold=True)
        
        # Aggiusta la larghezza delle colonne
        ws.column_dimensions['A'].width = 60  # Path File
        ws.column_dimensions['B'].width = 40  # Nome File
        ws.column_dimensions['C'].width = 15  # Esito
        ws.column_dimensions['D'].width = 60  # Link Report
        
        # Salva il file
        wb.save(str(report_path))
        
        logger.info(f"Report XLS generato: {report_path}")
        logger.info(f"Totale file inclusi nel report: {len(filtered_results)}")
        
        return str(report_path)
        
    except ImportError:
        raise
    except Exception as e:
        logger.error(f"Errore nella generazione del report XLS: {e}")
        raise

