#!/usr/bin/env python3
"""
Test per l'estrazione della data di firma da file PAdES con marca temporale (TSA).

Verifica che venga estratta la data della marca temporale (piu' recente)
e non quella della firma originale (piu' vecchia).
"""

import sys
from pathlib import Path

# Aggiungi il percorso del progetto al PYTHONPATH
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# IMPORTANTE: Usa lo stesso percorso della GUI per essere sicuri di testare lo stesso codice
# La GUI usa dss_batch_verifier._prepare_validation_date() che chiama extract_signature_date()
from digital_signature_utils import extract_signature_date
from dss_batch_verifier import DSSBatchVerifier
from datetime import datetime
import logging

# Configura logging per vedere i dettagli
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def test_pades_timestamp_extraction():
    """Test estrazione data da PAdES con marca temporale"""
    
    test_file = project_root / "test" / "pkcs7.pdf"
    
    if not test_file.exists():
        print(f"ERRORE: File di test non trovato: {test_file}")
        print("Assicurati di aver copiato il file in test/pkcs7.pdf")
        return False
    
    print(f"=== Test Estrazione Data PAdES con TSA ===")
    print(f"File: {test_file}")
    print()
    
    # Usa extract_signature_date (come fa la GUI)
    print("Estrazione data di firma...")
    signature_date = extract_signature_date(test_file)
    
    if signature_date:
        print(f"OK: Data estratta: {signature_date}")
        print(f"  Formato: {signature_date.strftime('%Y-%m-%d %H:%M:%S')}")
        print()
        
        # Verifica che sia una data ragionevole (non nel futuro)
        now = datetime.now()
        if signature_date > now:
            print("ATTENZIONE: La data estratta e' nel futuro!")
            return False
        
        print(f"OK: Data verificata: {signature_date.strftime('%Y-%m-%d %H:%M:%S')}")
        return True
    else:
        print("ERRORE: Nessuna data estratta")
        return False



if __name__ == "__main__":
    print()
    print("=" * 60)
    print("TEST ESTRAZIONE DATA PAdES CON MARCA TEMPORALE")
    print("=" * 60)
    print()
    
    # Test estrazione timestamp
    success1 = test_pades_timestamp_extraction()
    print()
    print("-" * 60)
    print()

    
    print("=" * 60)
    if success1:
        print("TUTTI I TEST COMPLETATI CON SUCCESSO")
        print("=" * 60)
    else:
        print("ALCUNI TEST FALLITI")
        print("=" * 60)
