#!/usr/bin/env python3
"""
Test che usa esattamente lo stesso percorso della GUI per verificare
che le date estratte siano corrette.
"""

import sys
from pathlib import Path

# Aggiungi il percorso principale al PYTHONPATH
sys.path.insert(0, str(Path(__file__).parent.parent))

from dss_batch_verifier import DSSBatchVerifier
from datetime import datetime

def test_files_with_gui_path():
    """Test usando esattamente lo stesso percorso della GUI"""
    print("=" * 80)
    print("TEST ESTRAZIONE DATE - PERCORSO GUI")
    print("=" * 80)
    print()
    print("Questo test usa dss_batch_verifier._prepare_validation_date()")
    print("che e' esattamente lo stesso codice chiamato dalla GUI.")
    print()
    
    # Inizializza DSSBatchVerifier come nella GUI
    # Dalla GUI: verifier = DSSBatchVerifier(
    #     server_url=self.get_clean_validator_url(),
    #     debug_mode=False,
    #     verification_date=None,
    #     delay_between_requests=self.delay_seconds.get(),
    #     naming_pattern=self.naming_pattern.get(),
    #     auth=self.dss_auth
    # )
    verifier = DSSBatchVerifier(
        server_url="http://localhost:8080",
        debug_mode=False,
        verification_date=None,
        delay_between_requests=2,
        naming_pattern="validita-firma-digitale_{date}_{filename}",
        auth=None
    )
    
    # File da testare
    test_files = [
        'test/pades-bes.pdf',
        'test/pkcs7.pdf'
    ]
    
    # Aggiungi file EsitoOK_*
    test_dir = Path(__file__).parent
    esito_files = list(test_dir.glob('EsitoOK_*.pdf'))
    test_files.extend([str(f) for f in esito_files])
    
    print(f"File da testare: {len(test_files)}")
    print()
    
    results = []
    for test_file_path in test_files:
        test_file = Path(test_file_path)
        if not test_file.exists():
            print(f"SKIP: {test_file.name} (non trovato)")
            continue
        
        print(f"{'=' * 80}")
        print(f"File: {test_file.name}")
        print(f"Percorso completo: {test_file}")
        print()
        
        # Usa _prepare_validation_date() (come fa la GUI)
        print("Chiamata: verifier._prepare_validation_date(test_file)")
        try:
            signature_date = verifier._prepare_validation_date(test_file)
            
            if signature_date:
                print(f"OK: Data estratta: {signature_date}")
                print(f"  Formato: {signature_date.strftime('%Y-%m-%d %H:%M:%S')}")
                
                # Verifica se la data e' ragionevole
                now = datetime.now()
                if signature_date > now:
                    print(f"  ATTENZIONE: Data nel futuro! (differenza: {signature_date - now})")
                else:
                    age = now - signature_date
                    print(f"  Eta': {age.days} giorni fa")
                
                results.append({
                    'file': test_file.name,
                    'date': signature_date,
                    'status': 'OK' if signature_date <= now else 'FUTURE'
                })
            else:
                print("ERRORE: Nessuna data estratta")
                results.append({
                    'file': test_file.name,
                    'date': None,
                    'status': 'NO_DATE'
                })
        except Exception as e:
            print(f"ERRORE: {e}")
            import traceback
            traceback.print_exc()
            results.append({
                'file': test_file.name,
                'date': None,
                'status': f'ERROR: {e}'
            })
        
        print()
    
    # Riepilogo
    print("=" * 80)
    print("RIEPILOGO")
    print("=" * 80)
    print()
    print(f"{'File':<60} {'Data':<20} {'Status'}")
    print("-" * 80)
    for r in results:
        date_str = r['date'].strftime('%Y-%m-%d %H:%M:%S') if r['date'] else 'N/A'
        print(f"{r['file']:<60} {date_str:<20} {r['status']}")
    print()
    
    return results

if __name__ == "__main__":
    test_files_with_gui_path()
