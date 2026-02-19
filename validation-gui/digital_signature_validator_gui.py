#!/usr/bin/env python3
"""
Digital Signature Validator GUI
Applicazione grafica per la validazione batch delle firme digitali

Autore: Raffaele P.
Versione: 1.0
"""

import atexit
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk, filedialog, messagebox, scrolledtext
from urllib.parse import urlparse

import requests
from requests.auth import HTTPBasicAuth

# Importa i moduli di validazione
try:
    from dss_batch_verifier import DSSBatchVerifier
except ImportError as e:
    print(f"Errore: Modulo di validazione DSS non trovato: {e}")
    sys.exit(1)


class GUILogHandler(logging.Handler):
    """Handler di logging personalizzato che invia i messaggi alla GUI"""
    def __init__(self, gui_instance):
        super().__init__()
        self.gui = gui_instance
    
    def emit(self, record):
        """Invia il messaggio di log alla GUI direttamente, senza chiamare log_message() per evitare duplicazioni"""
        try:
            # Formatta il messaggio (il formatter usa solo %(message)s, quindi non c'è timestamp/level)
            message = self.format(record)
            
            # Scrivi direttamente nella GUI senza chiamare log_message() per evitare ricorsioni
            if self.gui and hasattr(self.gui, 'log_text'):
                def write_to_gui(msg):
                    try:
                        timestamp = datetime.now().strftime("%H:%M:%S")
                        self.gui.log_text.config(state=tk.NORMAL)
                        self.gui.log_text.insert(tk.END, f"[{timestamp}] {msg}\n")
                        self.gui.log_text.config(state=tk.DISABLED)
                        self.gui.log_text.see(tk.END)
                    except Exception:
                        pass
                
                # Cattura il messaggio nella closure
                msg = message
                self.gui.root.after(0, lambda m=msg: write_to_gui(m))
        except Exception:
            # Ignora errori per evitare loop infiniti
            pass


class DigitalSignatureValidatorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Digital Signature Validator v1.0 Alpha")
        self.root.geometry("1000x900")
        self.root.resizable(True, True)
        
        # Imposta l'icona della finestra
        self._set_window_icon()
        
        # Configurazione font responsive
        self.setup_responsive_fonts()
        
        # Bind per ridimensionamento con throttling
        self.last_resize_time = 0
        self.root.bind('<Configure>', self.on_window_resize)
        
        # Variabili per i percorsi
        self.input_dir = tk.StringVar()
        # Imposta automaticamente la cartella di destinazione come Output nella directory dell'eseguibile
        if getattr(sys, 'frozen', False):
            # Eseguibile compilato
            base_dir = Path(sys.executable).parent
        else:
            # Script Python
            base_dir = Path(__file__).parent
        default_output = str(base_dir / "Output")
        self.download_dir = tk.StringVar(value=default_output)
        self.default_output = default_output  # Salva per uso successivo
        
        # I messaggi informativi verranno mostrati dopo la creazione dell'UI
        self.verification_date = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        self.validator_url = tk.StringVar(value="DSS (Personalizzato)")
        self.naming_pattern = tk.StringVar(value="validita-firma-digitale_{date}_{filename}")
        
        # Variabili per le opzioni (semplificate)
        self.validation_mode = tk.StringVar(value="auto")  # "auto", "manual", "fallback"
        self.delay_seconds = tk.IntVar(value=2)
        # Nuovi parametri per delay POST-GET
        self.post_get_delay = tk.DoubleVar(value=1.0)  # Delay tra POST e GET (secondi)
        
        # Parametri per filtraggio cartelle con regex
        self.enable_folder_filter = tk.BooleanVar(value=False)  # Abilita filtraggio cartelle
        self.folder_regex = tk.StringVar(value=".*\\.?A_CL$")  # Regex per filtraggio cartelle (supporta con e senza punto)
        
        # Parametro per tipo di report DSS
        self.dss_report_type = tk.StringVar(value="SIMPLE")  # SIMPLE o DETAILED
        
        # Parametro per URL DSS personalizzato (default http://localhost:8080)
        self.dss_custom_url = tk.StringVar(value="http://localhost:8080")
        # Valori fissi (non più configurabili dall'utente)
        self.download_reports = True  # Sempre attivo
        self.show_fallback_warning = True  # Sempre attivo
        
        # Variabili per gestione server DSS (semplificate - solo test disponibilità)
        self.dss_server_status = "UNKNOWN"  # Stato del server corrente: "ONLINE", "OFFLINE", "UNKNOWN"
        self.file_handling = "default"  # Comportamento predefinito
        
        # Credenziali per basic authentication del server DSS
        self.dss_auth = HTTPBasicAuth('dss_user', '35310@E41a')
        
        # Stato dell'operazione
        self.is_running = False
        
        # Registra handler per la chiusura dell'applicazione
        self.root.protocol("WM_DELETE_WINDOW", self._on_closing)
        atexit.register(self._cleanup_on_exit)
        
        self.setup_ui()
        # Rimossa la chiamata automatica a load_config() - l'utente può caricare la configurazione manualmente
    
    def _set_window_icon(self):
        """Imposta l'icona della finestra usando logo.png o logo.ico"""
        try:
            # Determina il percorso del file logo.png
            if getattr(sys, 'frozen', False):
                # Eseguibile compilato
                base_dir = Path(sys.executable).parent
            else:
                # Script Python
                base_dir = Path(__file__).parent
            
            # Cerca logo.png o logo.ico in diverse posizioni (priorità a resources/)
            # Su Windows, preferiamo .ico per migliore compatibilità
            possible_paths = []
            if sys.platform == "win32":
                # Su Windows, prova prima con .ico, poi con .png
                possible_paths.extend([
                    base_dir / "resources" / "logo.ico",
                    base_dir / "resources" / "logo.png",
                    base_dir / "installer" / "logo.ico",
                    base_dir / "installer" / "logo.png",
                    base_dir / "logo.ico",
                    base_dir / "logo.png",
                    Path(__file__).parent / "resources" / "logo.ico",
                    Path(__file__).parent / "resources" / "logo.png",
                    Path(__file__).parent / "installer" / "logo.ico",
                    Path(__file__).parent / "installer" / "logo.png",
                    Path(__file__).parent / "logo.ico",
                    Path(__file__).parent / "logo.png",
                ])
            else:
                # Su Unix/Linux, prova prima con .png
                possible_paths.extend([
                    base_dir / "resources" / "logo.png",
                    base_dir / "resources" / "logo.ico",
                    base_dir / "installer" / "logo.png",
                    base_dir / "installer" / "logo.ico",
                    base_dir / "logo.png",
                    base_dir / "logo.ico",
                    Path(__file__).parent / "resources" / "logo.png",
                    Path(__file__).parent / "resources" / "logo.ico",
                    Path(__file__).parent / "installer" / "logo.png",
                    Path(__file__).parent / "installer" / "logo.ico",
                    Path(__file__).parent / "logo.png",
                    Path(__file__).parent / "logo.ico",
                ])
            
            # Su Windows, cerca anche nella directory Program Files
            if sys.platform == "win32":
                program_files = Path(os.environ.get("ProgramFiles", "C:\\Program Files"))
                possible_paths.extend([
                    program_files / "DigitalSignatureValidator" / "resources" / "logo.ico",
                    program_files / "DigitalSignatureValidator" / "resources" / "logo.png",
                    program_files / "DigitalSignatureValidator" / "logo.ico",
                    program_files / "DigitalSignatureValidator" / "logo.png",
                    program_files / "DigitalSignatureValidator" / "installer" / "logo.ico",
                    program_files / "DigitalSignatureValidator" / "installer" / "logo.png",
                ])
            
            icon_path = None
            for path in possible_paths:
                if path and path.exists() and path.is_file():
                    icon_path = path
                    break
            
            if icon_path:
                # Usa iconphoto per supportare PNG su tutte le piattaforme
                try:
                    # Prova prima con PIL se disponibile (migliore supporto per PNG)
                    try:
                        from PIL import Image, ImageTk
                        img = Image.open(icon_path)
                        # Ridimensiona l'immagine se troppo grande (max 256x256 per le icone)
                        if img.width > 256 or img.height > 256:
                            img.thumbnail((256, 256), Image.Resampling.LANCZOS)
                        photo = ImageTk.PhotoImage(img)
                        self.root.iconphoto(False, photo)
                        # Mantieni un riferimento all'immagine per evitare che venga garbage collected
                        self._icon_photo = photo
                    except ImportError:
                        # Se PIL non è disponibile, prova con tkinter.PhotoImage (solo per PNG)
                        try:
                            photo = tk.PhotoImage(file=str(icon_path))
                            self.root.iconphoto(False, photo)
                            # Mantieni un riferimento all'immagine per evitare che venga garbage collected
                            self._icon_photo = photo
                        except Exception as e:
                            # Se anche questo fallisce, prova con iconbitmap (solo per .ico su Windows)
                            if sys.platform == "win32" and icon_path.suffix.lower() == '.ico':
                                try:
                                    self.root.iconbitmap(str(icon_path))
                                except Exception:
                                    pass
                    except Exception as e:
                        # Se PIL fallisce, prova con tkinter.PhotoImage
                        try:
                            photo = tk.PhotoImage(file=str(icon_path))
                            self.root.iconphoto(False, photo)
                            self._icon_photo = photo
                        except Exception:
                            # Ultimo tentativo: iconbitmap per .ico su Windows
                            if sys.platform == "win32" and icon_path.suffix.lower() == '.ico':
                                try:
                                    self.root.iconbitmap(str(icon_path))
                                except Exception:
                                    pass
                except Exception as e:
                    # Ignora errori nell'impostazione dell'icona
                    pass
        except Exception as e:
            # Ignora errori nell'impostazione dell'icona
            pass
    
    def setup_responsive_fonts(self):
        """Configura i font responsive basati sulla dimensione della finestra"""
        # Ottieni le dimensioni della finestra
        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        
        # Se le dimensioni non sono ancora disponibili, usa valori di default
        if width < 100 or height < 100:
            width, height = 1000, 800
        
        # Calcola dimensioni font basate sulla dimensione della finestra
        # Font più piccoli e omogenei
        base_size = max(9, min(width // 80, height // 60))
        
        # Font responsive omogeneizzati e più piccoli
        self.fonts = {
            'title': ('Arial', int(base_size * 1.4), 'bold'),
            'heading': ('Arial', int(base_size * 1.1), 'bold'),
            'normal': ('Arial', int(base_size * 1.0)),
            'small': ('Arial', int(base_size * 0.9)),
            'button': ('Arial', int(base_size * 1.0)),  # Stesso size di normal
            'log': ('Consolas', int(base_size * 0.85))
        }
        
        # Configura il font di default per tutti i widget
        self.root.option_add('*Font', self.fonts['normal'])
    
    def on_window_resize(self, event):
        """Gestisce il ridimensionamento della finestra con throttling"""
        # Solo per eventi di ridimensionamento effettivo, non per focus change
        if (event.widget == self.root and 
            event.type == '4' and 
            hasattr(event, 'width') and hasattr(event, 'height')):
            
            import time
            current_time = time.time()
            # Throttling: aggiorna solo ogni 1000ms per evitare ridisegni continui
            if current_time - self.last_resize_time > 1.0:
                self.last_resize_time = current_time
                # Aggiorna i font quando la finestra viene ridimensionata
                self.setup_responsive_fonts()
                self.update_fonts()
    
    def update_fonts(self):
        """Aggiorna i font di tutti i widget esistenti"""
        try:
            # Aggiorna il font del titolo
            for widget in self.root.winfo_children():
                self._update_widget_fonts(widget)
        except:
            pass  # Ignora errori durante l'aggiornamento
    
    def _update_widget_fonts(self, widget):
        """Aggiorna ricorsivamente i font dei widget"""
        try:
            if hasattr(widget, 'configure'):
                widget_type = str(widget.winfo_class())
                
                if 'Label' in widget_type:
                    # Titoli principali
                    if 'title' in str(widget.cget('text')).lower():
                        widget.configure(font=self.fonts['title'])
                    elif any(word in str(widget.cget('text')).lower() for word in ['configurazione', 'modalità', 'gestione']):
                        widget.configure(font=self.fonts['heading'])
                    else:
                        widget.configure(font=self.fonts['normal'])
                
                elif 'Button' in widget_type:
                    widget.configure(font=self.fonts['button'])
                
                elif 'Entry' in widget_type or 'Combobox' in widget_type or 'Spinbox' in widget_type:
                    widget.configure(font=self.fonts['normal'])
                
                elif 'Radiobutton' in widget_type or 'Checkbutton' in widget_type:
                    # I widget ttk non supportano il parametro font direttamente
                    # Il font viene gestito tramite il font di default
                    pass
                
                elif 'Text' in widget_type:
                    widget.configure(font=self.fonts['log'])
            
            # Aggiorna i widget figli
            for child in widget.winfo_children():
                self._update_widget_fonts(child)
        except:
            pass  # Ignora errori sui singoli widget
    
    def setup_ui(self):
        """Configura l'interfaccia utente"""
        
        # PanedWindow per permettere il ridimensionamento della sezione log
        # Questo permette di trascinare il separatore tra i controlli e l'area log
        main_paned = ttk.PanedWindow(self.root, orient=tk.VERTICAL)
        main_paned.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Configurazione responsive per la finestra principale
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        
        # Frame scrollabile per i controlli (parte superiore)
        # Questo permette di vedere tutti i controlli anche su schermi piccoli
        controls_container = ttk.Frame(main_paned)
        main_paned.add(controls_container, weight=1)
        
        # Canvas con scrollbar per il frame principale dei controlli
        canvas = tk.Canvas(controls_container, highlightthickness=0)
        scrollbar = ttk.Scrollbar(controls_container, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        
        # Funzione per aggiornare la scrollregion quando il contenuto cambia
        def update_scrollregion(event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
        
        scrollable_frame.bind("<Configure>", update_scrollregion)
        
        # Configura il canvas per ridimensionare il frame quando il canvas viene ridimensionato
        def on_canvas_configure(event):
            canvas_width = event.width
            canvas.itemconfig(canvas_window, width=canvas_width)
        
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind('<Configure>', on_canvas_configure)
        
        # Aggiungi scroll con rotella del mouse
        def on_mousewheel(event):
            # Scroll della canvas quando la rotella del mouse viene usata
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        
        def on_mousewheel_macos_up(event):
            canvas.yview_scroll(-1, "units")
        
        def on_mousewheel_macos_down(event):
            canvas.yview_scroll(1, "units")
        
        # Bind per scroll con rotella del mouse (Windows e Linux)
        canvas.bind("<MouseWheel>", on_mousewheel)
        # Bind per scroll con rotella del mouse (MacOS)
        canvas.bind("<Button-4>", on_mousewheel_macos_up)
        canvas.bind("<Button-5>", on_mousewheel_macos_down)
        
        # Salva le funzioni di scroll come attributi dell'istanza per uso futuro
        self._on_mousewheel = on_mousewheel
        self._on_mousewheel_macos_up = on_mousewheel_macos_up
        self._on_mousewheel_macos_down = on_mousewheel_macos_down
        self._scrollable_frame = scrollable_frame
        
        # Pack canvas e scrollbar
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # Salva il riferimento al canvas per uso futuro
        self.controls_canvas = canvas
        
        # Frame principale per i controlli (dentro il frame scrollabile)
        main_frame = ttk.Frame(scrollable_frame, padding="10")
        main_frame.pack(fill="both", expand=True)
        
        # Configurazione responsive per il frame principale
        main_frame.columnconfigure(0, weight=0)  # Colonne label (fisse)
        main_frame.columnconfigure(1, weight=1)  # Colonne input (espandibili)
        main_frame.columnconfigure(2, weight=0)  # Colonne bottoni (fisse)
        
        # Titolo
        title_label = ttk.Label(main_frame, text="Digital Signature Validator", 
                               font=self.fonts['title'])
        title_label.grid(row=0, column=0, columnspan=3, pady=(0, 20))
        
        # Sezione Input
        self.create_section(main_frame, "Configurazione Input", 1)
        
        # Cartella input
        ttk.Label(main_frame, text="Cartella file firmati:").grid(row=2, column=0, sticky=tk.W, pady=2)
        ttk.Entry(main_frame, textvariable=self.input_dir, width=50).grid(row=2, column=1, sticky=(tk.W, tk.E), padx=(5, 5))
        ttk.Button(main_frame, text="Sfoglia", command=self.browse_input_dir).grid(row=2, column=2, padx=(5, 0))
        
        # Modalità di validazione
        ttk.Label(main_frame, text="Modalità di validazione:").grid(row=3, column=0, sticky=tk.W, pady=2)
        validation_frame = ttk.Frame(main_frame)
        validation_frame.grid(row=3, column=1, sticky=(tk.W, tk.E), padx=(5, 5))
        
        ttk.Radiobutton(validation_frame, text="Data estratta automaticamente", 
                       variable=self.validation_mode, value="auto").pack(anchor=tk.W)
        ttk.Radiobutton(validation_frame, text="Data specifica", 
                       variable=self.validation_mode, value="manual").pack(anchor=tk.W)
        
        # Data di verifica (solo per modalità manuale)
        ttk.Label(main_frame, text="Data di verifica:").grid(row=4, column=0, sticky=tk.W, pady=2)
        date_frame = ttk.Frame(main_frame)
        date_frame.grid(row=4, column=1, sticky=(tk.W, tk.E), padx=(5, 5))
        ttk.Entry(date_frame, textvariable=self.verification_date, width=15).pack(side=tk.LEFT)
        ttk.Label(date_frame, text="(YYYY-MM-DD)").pack(side=tk.LEFT, padx=(5, 0))
        
        # Filtraggio cartelle (nella sezione Input)
        ttk.Label(main_frame, text="Filtraggio cartelle:").grid(row=5, column=0, sticky=tk.W, pady=2)
        folder_filter_frame = ttk.Frame(main_frame)
        folder_filter_frame.grid(row=5, column=1, sticky=(tk.W, tk.E), padx=(5, 5))
        
        self.folder_filter_checkbox = ttk.Checkbutton(folder_filter_frame, 
                                                     text="Abilita filtraggio cartelle con regex", 
                                                     variable=self.enable_folder_filter,
                                                     command=self._on_folder_filter_toggle)
        self.folder_filter_checkbox.pack(anchor=tk.W)
        
        # Regex per filtraggio cartelle (abilitato solo se checkbox è selezionato)
        ttk.Label(main_frame, text="Regex cartelle:").grid(row=6, column=0, sticky=tk.W, pady=2)
        self.folder_regex_entry = ttk.Entry(main_frame, textvariable=self.folder_regex, width=30, state="disabled")
        self.folder_regex_entry.grid(row=6, column=1, sticky=(tk.W, tk.E), padx=(5, 5))
        
        # Label di aiuto per la regex
        ttk.Label(main_frame, text="Esempio: .*\\.?A_CL$ per cartelle come A_CL, 001.A_CL, 020.A_CL",
                 font=self.fonts['small']).grid(row=7, column=1, sticky=tk.W, padx=(5, 0))
        
        # Opzioni avanzate rimosse - ora sono valori fissi
        
        # Sezione Output
        self.create_section(main_frame, "Configurazione Output", 8)
        
        # Cartella download report PDF (unificata)
        ttk.Label(main_frame, text="Cartella report validità finali:").grid(row=9, column=0, sticky=tk.W, pady=2)
        ttk.Entry(main_frame, textvariable=self.download_dir, width=50).grid(row=9, column=1, sticky=(tk.W, tk.E), padx=(5, 5))
        ttk.Button(main_frame, text="Sfoglia", command=self.browse_download_dir).grid(row=9, column=2, padx=(5, 0))
        
        # Pattern di naming
        ttk.Label(main_frame, text="Pattern naming file:").grid(row=10, column=0, sticky=tk.W, pady=2)
        ttk.Entry(main_frame, textvariable=self.naming_pattern, width=50).grid(row=10, column=1, sticky=(tk.W, tk.E), padx=(5, 5))
        ttk.Label(main_frame, text="Variabili: {date}, {filename}").grid(row=11, column=1, sticky=tk.W, padx=(5, 0))
        
        # Download automatico sempre attivo (rimosso checkbox)
        
        # Sezione Validatore
        self.create_section(main_frame, "Configurazione Validatore", 12)
        
        # URL validatore (ora come menù a tendina)
        ttk.Label(main_frame, text="URL Validatore:").grid(row=13, column=0, sticky=tk.W, pady=2)
        validator_url_frame = ttk.Frame(main_frame)
        validator_url_frame.grid(row=13, column=1, sticky=(tk.W, tk.E), padx=(5, 5))
        
        self.validator_url_combo = ttk.Combobox(validator_url_frame, textvariable=self.validator_url, 
                                               values=["DSS (Personalizzato)"], 
                                               state="readonly", width=50)
        self.validator_url_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.validator_url_combo.bind('<<ComboboxSelected>>', self._on_validator_url_change)
        # Disabilita il combobox dato che c'è solo un'opzione (DSS)
        self.validator_url_combo.config(state="disabled")
        
        # URL DSS personalizzato (sempre visibile, DSS è l'unica opzione)
        self.dss_url_label = ttk.Label(main_frame, text="URL DSS Server:")
        self.dss_url_label.grid(row=14, column=0, sticky=tk.W, pady=2)
        
        # Frame per URL e bottoni
        self.dss_url_frame = ttk.Frame(main_frame)
        self.dss_url_frame.grid(row=14, column=1, sticky=(tk.W, tk.E), padx=(5, 5))
        
        # Input URL ridotto
        self.dss_url_entry = ttk.Entry(self.dss_url_frame, textvariable=self.dss_custom_url, width=30)
        self.dss_url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.dss_url_entry.bind('<KeyRelease>', self._on_dss_url_change)
        
        # Bottone Verifica - sempre "Verifica", non mostra lo stato
        self.dss_status_button = ttk.Button(self.dss_url_frame, text="Verifica", command=self._on_status_button_click, width=10)
        self.dss_status_button.pack(side=tk.LEFT, padx=(5, 5))
        
        # Label per mostrare lo stato del server (ONLINE/OFFLINE)
        self.dss_running_url_label = ttk.Label(self.dss_url_frame, text="", foreground="gray", font=("TkDefaultFont", 9))
        self.dss_running_url_label.pack(side=tk.LEFT, padx=(5, 0))
        
        # Mostra sempre i controlli DSS (DSS è l'unica opzione)
        
        # Delay tra richieste
        ttk.Label(main_frame, text="Delay tra richieste (sec):").grid(row=15, column=0, sticky=tk.W, pady=2)
        ttk.Spinbox(main_frame, from_=1, to=60, textvariable=self.delay_seconds, width=10).grid(row=15, column=1, sticky=tk.W, padx=(5, 5))
        
        # Delay POST-GET (solo per PosteCert, nascosto - DSS è l'unica opzione)
        self.post_get_delay_label = ttk.Label(main_frame, text="Delay POST-GET (sec):")
        self.post_get_delay_label.grid(row=16, column=0, sticky=tk.W, pady=2)
        self.post_get_delay_label.grid_remove()  # Nascondi - DSS è l'unica opzione
        self.post_get_delay_spinbox = ttk.Spinbox(main_frame, from_=0.5, to=10.0, increment=0.5, textvariable=self.post_get_delay, width=10)
        self.post_get_delay_spinbox.grid(row=16, column=1, sticky=tk.W, padx=(5, 5))
        self.post_get_delay_spinbox.grid_remove()  # Nascondi - DSS è l'unica opzione
        
        # Tipo di report DSS (sempre visibile, DSS è l'unica opzione)
        self.dss_report_type_label = ttk.Label(main_frame, text="Tipo report DSS:")
        self.dss_report_type_label.grid(row=16, column=0, sticky=tk.W, pady=2)
        
        self.dss_report_frame = ttk.Frame(main_frame)
        self.dss_report_frame.grid(row=16, column=1, sticky=(tk.W, tk.E), padx=(5, 5))
        
        ttk.Radiobutton(self.dss_report_frame, text="SIMPLE", 
                       variable=self.dss_report_type, value="SIMPLE").pack(anchor=tk.W)
        ttk.Radiobutton(self.dss_report_frame, text="DETAILED", 
                       variable=self.dss_report_type, value="DETAILED").pack(anchor=tk.W)
        
        # Bind per mostrare/nascondere i controlli in base al tipo di validatore
        self.validator_url.trace('w', self._on_validator_url_change)
        
        # Configura l'interfaccia per DSS (unica opzione disponibile)
        self._on_validator_url_change()
        
        # Test automatico di disponibilità del server DSS all'avvio
        def auto_check_server():
            """Verifica automaticamente la disponibilità del server DSS all'avvio"""
            import time
            time.sleep(1)  # Attendi che l'UI sia completamente caricata
            
            # Ottieni l'URL corrente dal campo di input
            current_url = self.dss_custom_url.get().strip()
            if not current_url:
                current_url = "http://localhost:8080"
            
            # Verifica la disponibilità del server
            self.log_message(f"Verifica disponibilità server DSS su {current_url}...")
            self._check_dss_server_status(is_manual_check=False)
        
        # Verifica la disponibilità del server in un thread separato per non bloccare l'UI
        threading.Thread(target=auto_check_server, daemon=True).start()
        
        
        # Timezone offset (solo se conversione UTC è abilitata) - COMMENTATO: rimozione feature UTC
        # ttk.Label(main_frame, text="Timezone offset (ore):").grid(row=18, column=0, sticky=tk.W, pady=2)
        # ttk.Spinbox(main_frame, from_=-12, to=14, textvariable=self.timezone_offset, width=10).grid(row=18, column=1, sticky=tk.W, padx=(5, 5))
        
        # Sezione Controlli
        self.create_section(main_frame, "Controlli", 17)
        
        # Pulsanti
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=20, column=0, columnspan=3, pady=10)
        
        self.start_button = ttk.Button(button_frame, text="Avvia Validazione", 
                                     command=self.start_validation, style="Accent.TButton")
        self.start_button.pack(side=tk.LEFT, padx=(0, 10))
        
        self.stop_button = ttk.Button(button_frame, text="Ferma", 
                                    command=self.stop_validation, state="disabled")
        self.stop_button.pack(side=tk.LEFT, padx=(0, 10))
        
        ttk.Button(button_frame, text="Salva Configurazione", 
                  command=self.save_config).pack(side=tk.LEFT, padx=(0, 10))
        
        ttk.Button(button_frame, text="Carica Configurazione", 
                  command=self.load_config).pack(side=tk.LEFT)
        
        # Progress bar
        self.progress = ttk.Progressbar(main_frame, mode='indeterminate')
        self.progress.grid(row=21, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=10)
        
        # Frame per l'area log (parte inferiore, ridimensionabile con PanedWindow)
        log_frame = ttk.Frame(main_paned)
        main_paned.add(log_frame, weight=2)  # Peso maggiore per dare più spazio iniziale al log
        
        # Sezione Log Operazioni
        log_section_label = ttk.Label(log_frame, text="Log Operazioni", font=self.fonts['heading'])
        log_section_label.pack(anchor=tk.W, padx=10, pady=(10, 5))
        
        # ScrolledText ridimensionabile
        self.log_text = scrolledtext.ScrolledText(log_frame, height=15, width=100, font=self.fonts['log'], 
                                                 wrap=tk.WORD, state=tk.DISABLED)
        self.log_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        
        # Salva il riferimento al PanedWindow per uso futuro
        self.main_paned = main_paned
        
        # Configura lo scroll con rotella del mouse per tutti i widget del frame scrollabile
        # (deve essere fatto dopo che tutti i widget sono stati aggiunti)
        self._bind_mousewheel_to_widgets(self._scrollable_frame)
        
        # Mostra i messaggi informativi iniziali
        self._show_initial_messages(self.default_output)
        
        # Configura logging handler personalizzato per mostrare i log nella GUI
        self._setup_logging_handler()
    
    def _bind_mousewheel_to_widgets(self, parent):
        """Riproga ricorsivamente il bind per scroll ai widget figli"""
        for child in parent.winfo_children():
            try:
                child.bind("<MouseWheel>", self._on_mousewheel)
                child.bind("<Button-4>", self._on_mousewheel_macos_up)
                child.bind("<Button-5>", self._on_mousewheel_macos_down)
                # Chiamata ricorsiva per i widget annidati
                self._bind_mousewheel_to_widgets(child)
            except:
                # Alcuni widget potrebbero non supportare il bind
                pass
    
    def _show_initial_messages(self, default_output):
        """Mostra i messaggi informativi iniziali"""
        self.log_message("Cartella di destinazione impostata automaticamente a: " + default_output)
        self.log_message("   Puoi modificarla cliccando su 'Sfoglia' accanto alla cartella download")
    
    def _on_folder_filter_toggle(self):
        """Gestisce l'abilitazione/disabilitazione del campo regex"""
        if self.enable_folder_filter.get():
            self.folder_regex_entry.config(state="normal")
            self.log_message("Filtraggio cartelle abilitato")
            self.log_message(f"   Regex: {self.folder_regex.get()}")
        else:
            self.folder_regex_entry.config(state="disabled")
            self.log_message("Filtraggio cartelle disabilitato")
    
    def _on_validator_url_change(self, *args):
        """Gestisce il cambio dell'URL del validatore per mostrare/nascondere controlli specifici"""
        # DSS è l'unica opzione disponibile - mostra sempre i controlli DSS
        url_text = self.validator_url.get()
        
        # Mostra sempre i controlli DSS (DSS è l'unica opzione)
        # Nota: dss_url_entry è ora gestito con pack() in un frame, non con grid()
        self.dss_url_label.grid()
        # Il frame dss_url_frame è già visibile e gestito con grid()
        # I suoi figli (entry e bottoni) sono gestiti con pack()
        self.post_get_delay_label.grid_remove()
        self.post_get_delay_spinbox.grid_remove()
        self.dss_report_type_label.grid()
        self.dss_report_frame.grid()
        
        # Log solo se non è la chiamata iniziale (per evitare log all'avvio)
        if args and len(args) > 0:
            self.log_message("Modalità DSS Validation Server attivata")
    
    def get_clean_validator_url(self):
        """Restituisce solo l'URL pulito senza il testo descrittivo"""
        url_text = self.validator_url.get()
        
        if "DSS" in url_text:
            # Per DSS, usa l'URL personalizzato
            return self.dss_custom_url.get()
        else:
            # Solo DSS supportato
            return url_text
    
    def _parse_dss_url(self, url):
        """Parsea l'URL DSS per estrarre host e porta"""
        try:
            parsed = urlparse(url)
            host = parsed.hostname or "localhost"
            port = parsed.port or (8080 if parsed.scheme == "http" else 8443)
            return host, port
        except Exception as e:
            self.log_message(f"Errore nel parsing dell'URL: {e}")
            return None, None
    
    def _is_port_occupied(self, host, port):
        """Verifica se una porta è occupata tentando di connettersi"""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(1)
            result = sock.connect_ex((host, port))
            sock.close()
            return result == 0  # Se result == 0, la porta è occupata
        except Exception:
            return False
    
    def _find_java_dss_server_process(self):
        """Trova il processo Java dss-validation-server tra i processi in esecuzione
        
        Cerca processi Java che contengono "dss-validation-server" o "dss-validationserver*.jar" nel path.
        
        Returns:
            int: PID del processo trovato, o None se non trovato
        """
        try:
            if sys.platform == "win32":
                # Su Windows, usa tasklist per trovare i processi Java
                result = subprocess.run(
                    ["tasklist", "/FI", "IMAGENAME eq java.exe", "/FO", "CSV", "/NH"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                if result.returncode == 0 and result.stdout:
                    # Cerca tra i processi Java quello che contiene "dss-validation-server" o "dss-validationserver*.jar"
                    for line in result.stdout.strip().split('\n'):
                        if not line:
                            continue
                        # Il formato CSV è: "Nome","PID","Nome sessione","Num sessione","Uso memoria"
                        parts = line.split('","')
                        if len(parts) >= 2:
                            try:
                                pid = int(parts[1].strip('"'))
                                # Verifica la riga di comando del processo per trovare dss-validation-server
                                # Usa wmic per ottenere la riga di comando completa
                                wmic_result = subprocess.run(
                                    ["wmic", "process", "where", f"ProcessId={pid}", "get", "CommandLine", "/format:list"],
                                    capture_output=True,
                                    text=True,
                                    timeout=5
                                )
                                if wmic_result.returncode == 0 and wmic_result.stdout:
                                    command_line = wmic_result.stdout.lower()
                                    # Cerca "dss-validation" seguito da qualsiasi cosa (regex: dss-validation*)
                                    import re
                                    if re.search(r'dss-validation[^\s]*', command_line):
                                        return pid
                            except (ValueError, IndexError):
                                continue
            else:
                # Su Unix, usa ps per trovare i processi Java
                result = subprocess.run(
                    ["ps", "aux"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                if result.returncode == 0 and result.stdout:
                    import re
                    for line in result.stdout.split('\n'):
                        line_lower = line.lower()
                        if "java" in line_lower and re.search(r'dss-validation[^\s]*', line_lower):
                            parts = line.split()
                            if len(parts) >= 2:
                                try:
                                    return int(parts[1])  # PID è il secondo campo
                                except (ValueError, IndexError):
                                    continue
        except Exception as e:
            self.log_message(f"Errore durante la ricerca del processo Java dss-validation-server: {e}")
        return None
    
    def _find_dss_jar(self):
        """Trova il JAR del server DSS"""
        # Cerca in varie posizioni possibili
        possible_paths = []
        
        # Se è un eseguibile compilato, cerca PRIMA nella directory dell'eseguibile
        if getattr(sys, 'frozen', False):
            # Se è un eseguibile compilato, cerca nella directory dell'eseguibile
            install_dir = Path(sys.executable).parent
            possible_paths.extend([
                install_dir / "dss-validation-server-6.3.jar",
                install_dir / "dss-server.jar",
                install_dir / "dss-validation-server.jar",
            ])
        
        # Poi cerca nella cartella installer (per test)
        possible_paths.extend([
            Path(__file__).parent / "installer" / "dss-validation-server-6.3.jar",
            Path(__file__).parent / "installer" / "dss-server.jar",
            Path(__file__).parent / "installer" / "dss-validation-server.jar",
        ])
        
        # Poi cerca nella directory di installazione standard (per installazione finale)
        if not getattr(sys, 'frozen', False):
            # Se è uno script Python, cerca nella directory del file
            install_dir = Path(__file__).parent
        possible_paths.extend([
            install_dir / "dss-server" / "dss-validation-server-6.3.jar",
            install_dir / "dss-server" / "dss-server.jar",
            install_dir / "dss-server" / "dss-validation-server.jar",
            install_dir / "dss-validation-server-6.3.jar",
            install_dir / "dss-server.jar",
            install_dir / "dss-validation-server.jar",
        ])
        
        # Poi cerca nella directory corrente
        possible_paths.extend([
            Path("dss-validation-server-6.3.jar"),
            Path("dss-server.jar"),
            Path("dss-validation-server.jar"),
        ])
        
        # Infine cerca nella directory Program Files (installazione standard Windows)
        if sys.platform == "win32":
            program_files = Path(os.environ.get("ProgramFiles", "C:\\Program Files"))
            possible_paths.extend([
                program_files / "DigitalSignatureValidator" / "dss-server" / "dss-validation-server-6.3.jar",
                program_files / "DigitalSignatureValidator" / "dss-server" / "dss-server.jar",
                program_files / "DigitalSignatureValidator" / "dss-validation-server-6.3.jar",
            ])
        
        for path in possible_paths:
            if path and path.exists():
                return str(path)
        
        return None
    
    def _find_java_executable(self):
        """Trova l'eseguibile Java della JDK 24"""
        # Cerca in varie posizioni possibili
        possible_paths = []
        
        # Se è un eseguibile compilato, cerca PRIMA nella directory dell'eseguibile
        if getattr(sys, 'frozen', False):
            # Se è un eseguibile compilato, cerca nella directory dell'eseguibile
            install_dir = Path(sys.executable).parent
            # Path relativo alla directory dell'eseguibile: jdk-24\bin\java.exe
            possible_paths.extend([
                install_dir / "jdk-24" / "bin" / "java.exe",
                install_dir / "jdk-24" / "bin" / "java",
            ])
        
        # Poi cerca nella cartella installer (per test)
        possible_paths.extend([
            Path(__file__).parent / "installer" / "jdk-24" / "bin" / "java.exe",
            Path(__file__).parent / "installer" / "jdk-24" / "bin" / "java",
        ])
        
        # Poi cerca nella directory di installazione standard (per installazione finale)
        if not getattr(sys, 'frozen', False):
            # Se è uno script Python, cerca nella directory del file
            install_dir = Path(__file__).parent
        possible_paths.extend([
            install_dir / "jdk-24" / "bin" / "java.exe",
            install_dir / "jdk-24" / "bin" / "java",
            install_dir / "dss-server" / "jdk-24" / "bin" / "java.exe",
            install_dir / "dss-server" / "jdk-24" / "bin" / "java",
        ])
        
        # Poi cerca nella directory corrente
        possible_paths.extend([
            Path("jdk-24") / "bin" / "java.exe",
            Path("jdk-24") / "bin" / "java",
        ])
        
        # Infine cerca nella directory Program Files (installazione standard Windows)
        if sys.platform == "win32":
            program_files = Path(os.environ.get("ProgramFiles", "C:\\Program Files"))
            possible_paths.extend([
                program_files / "DigitalSignatureValidator" / "dss-server" / "jdk-24" / "bin" / "java.exe",
                program_files / "DigitalSignatureValidator" / "jdk-24" / "bin" / "java.exe",
            ])
        
        # Cerca prima nei path specifici
        for path in possible_paths:
            if path.exists():
                return str(path.absolute())
        
        # Se non trovato, cerca java nel PATH
        try:
            if sys.platform == "win32":
                result = subprocess.run(["where", "java"], 
                                      capture_output=True, text=True, timeout=2)
            else:
                result = subprocess.run(["which", "java"], 
                                      capture_output=True, text=True, timeout=2)
            if result.returncode == 0:
                java_path = result.stdout.strip().split('\n')[0]
                if java_path:
                    return java_path
        except:
            pass
        
        return None
    
    def _find_dss_lib(self):
        """Trova la directory lib per il classpath"""
        # Cerca in varie posizioni possibili
        possible_paths = []
        
        # Se è un eseguibile compilato, cerca PRIMA nella directory dell'eseguibile
        if getattr(sys, 'frozen', False):
            # Se è un eseguibile compilato, cerca nella directory dell'eseguibile
            install_dir = Path(sys.executable).parent
            # Path relativo alla directory dell'eseguibile: lib\
            possible_paths.append(install_dir / "lib")
        
        # Poi cerca nella cartella installer (per test)
        possible_paths.append(Path(__file__).parent / "installer" / "lib")
        
        # Poi cerca nella directory di installazione standard (per installazione finale)
        if not getattr(sys, 'frozen', False):
            # Se è uno script Python, cerca nella directory del file
            install_dir = Path(__file__).parent
        possible_paths.extend([
            install_dir / "dss-server" / "lib",
            install_dir / "lib",
        ])
        
        # Poi cerca nella directory corrente
        possible_paths.append(Path("lib"))
        
        # Infine cerca nella directory Program Files (installazione standard Windows)
        if sys.platform == "win32":
            program_files = Path(os.environ.get("ProgramFiles", "C:\\Program Files"))
            possible_paths.extend([
                program_files / "DigitalSignatureValidator" / "dss-server" / "lib",
                program_files / "DigitalSignatureValidator" / "lib",
            ])
        
        for path in possible_paths:
            if path and path.exists() and path.is_dir():
                return str(path)
        
        return None
    
    def _on_dss_url_change(self, event=None):
        """Gestisce il cambio dell'URL DSS e aggiorna label e bottoni"""
        current_url = self.dss_custom_url.get().strip()
        
        if not current_url:
            # URL vuoto - reset stato
            self.dss_server_status = "UNKNOWN"
            if self.dss_running_url_label:
                self.dss_running_url_label.config(text="", foreground="gray")
            # Il bottone rimane sempre "Verifica"
            self.dss_status_button.config(text="Verifica", state="normal")
            return
        
        # Verifica se l'URL è valido prima di procedere
        host, port = self._parse_dss_url(current_url)
        if host is None or port is None:
            # URL non valido - mostra errore
            if self.dss_running_url_label:
                self.dss_running_url_label.config(text="URL non valido", foreground="red")
            # Il bottone rimane sempre "Verifica"
            self.dss_status_button.config(text="Verifica", state="normal")
            return
        
        # Reset label e verifica automaticamente la disponibilità del server
        if self.dss_running_url_label:
            self.dss_running_url_label.config(text="Verifica...", foreground="gray")
        # Il bottone rimane sempre "Verifica"
        self.dss_status_button.config(text="Verifica", state="normal")
        
        # Verifica automaticamente la disponibilità del server
        self._check_dss_server_status(is_manual_check=False)
    
    def _on_status_button_click(self):
        """Gestisce il click sul bottone Verifica - esegue sempre la verifica"""
        # Il bottone dice sempre "Verifica", quindi esegui sempre il controllo
        self._check_dss_server_status(is_manual_check=True)
    
    def _check_dss_server_status(self, is_manual_check=False):
        """Verifica lo stato del server DSS con una semplice chiamata HTTP GET
        
        Args:
            is_manual_check: Se True, è una chiamata manuale dall'utente (mostra "Verifica...")
        """
        url = self.dss_custom_url.get().strip()
        
        if not url:
            if is_manual_check:
                messagebox.showerror("Errore", "Inserire un URL valido per il server DSS")
            return
        
        # Disabilita il bottone durante il controllo solo se è una chiamata manuale
        if is_manual_check:
            self.dss_status_button.config(state="disabled", text="Verifica...")
        
        def check_status():
            try:
                # Test semplice di disponibilità: chiamata HTTP GET verso /api/validate
                # Per HTTPS su localhost, disabilita la verifica del certificato SSL (self-signed)
                verify_ssl = not (url.startswith('https://localhost') or url.startswith('https://127.0.0.1'))
                
                # Costruisci l'URL completo con il path /api/validate
                check_url = url.rstrip('/') + '/api/validate'
                
                # Prova prima senza autenticazione (il server potrebbe non richiederla per il controllo base)
                # Se fallisce con 401/403, prova con autenticazione
                try:
                    response = requests.get(check_url, timeout=5, verify=verify_ssl)
                    # Se la risposta è 401 o 403, prova con autenticazione
                    if response.status_code in [401, 403]:
                        response = requests.get(check_url, timeout=5, auth=self.dss_auth, verify=verify_ssl)
                except requests.exceptions.ConnectionError:
                    # Se c'è un errore di connessione, prova comunque con autenticazione
                    response = requests.get(check_url, timeout=5, auth=self.dss_auth, verify=verify_ssl)
                
                # Qualsiasi risposta HTTP indica che il server è online
                # Status 200 = OK, 405 = Method Not Allowed (ma server risponde), ecc.
                # Solo ConnectionError indica che il server è offline
                if response.status_code in [200, 405]:
                    # Il server risponde - è ONLINE
                    # 200 = OK, 405 = Method Not Allowed (ma il server esiste e risponde)
                    self.dss_server_status = "ONLINE"
                    
                    # Funzione per aggiornare UI
                    def update_ui_online():
                        # Il bottone rimane sempre "Verifica"
                        self.dss_status_button.config(text="Verifica", state="normal")
                        # Lo stato viene mostrato nella label
                        if self.dss_running_url_label:
                            self.dss_running_url_label.config(
                                text="ONLINE", 
                                foreground="green"
                            )
                    
                    self.root.after(0, update_ui_online)
                    
                    if is_manual_check:
                        if response.status_code == 200:
                            self.log_message(f"Server DSS ONLINE su {url}")
                        else:
                            self.log_message(f"Server DSS ONLINE su {url} (status: {response.status_code} - server risponde)")
                else:
                    # Altri codici di stato (404, 500, ecc.) - considera comunque online se risponde
                    # Solo se non c'è risposta (ConnectionError) è offline
                    self.dss_server_status = "ONLINE"
                    
                    def update_ui_online_other():
                        # Il bottone rimane sempre "Verifica"
                        self.dss_status_button.config(text="Verifica", state="normal")
                        # Lo stato viene mostrato nella label
                        if self.dss_running_url_label:
                            self.dss_running_url_label.config(
                                text="ONLINE", 
                                foreground="green"
                            )
                    
                    self.root.after(0, update_ui_online_other)
                    
                    if is_manual_check:
                        self.log_message(f"Server DSS ONLINE su {url} (status: {response.status_code} - server risponde)")
            except requests.exceptions.ConnectionError:
                # Il server non risponde - è OFFLINE
                self.dss_server_status = "OFFLINE"
                
                def update_ui_connection_error():
                    # Il bottone rimane sempre "Verifica"
                    self.dss_status_button.config(text="Verifica", state="normal")
                    # Lo stato viene mostrato nella label
                    if self.dss_running_url_label:
                        self.dss_running_url_label.config(
                            text="OFFLINE", 
                            foreground="red"
                        )
                
                self.root.after(0, update_ui_connection_error)
                
                if is_manual_check:
                    self.log_message(f"Server DSS OFFLINE su {url} (connessione rifiutata)")
            except Exception as e:
                # Errore durante la verifica - è OFFLINE
                self.dss_server_status = "OFFLINE"
                
                def update_ui_exception():
                    # Il bottone rimane sempre "Verifica"
                    self.dss_status_button.config(text="Verifica", state="normal")
                    # Lo stato viene mostrato nella label
                    if self.dss_running_url_label:
                        self.dss_running_url_label.config(
                            text="OFFLINE", 
                            foreground="red"
                        )
                
                self.root.after(0, update_ui_exception)
                
                if is_manual_check:
                    self.log_message(f"Errore nel controllo dello stato del server: {e}")
                    import traceback
                    self.log_message(f"Dettagli errore: {traceback.format_exc()}")
        
        # Esegui il controllo in un thread separato per non bloccare l'UI
        threading.Thread(target=check_status, daemon=True).start()
    
    def _start_health_check_polling(self, url=None):
        """Avvia l'aggiornamento di stato del server DSS (non più utilizzato - mantenuto per retrocompatibilità)"""
        # Questa funzione non è più utilizzata - gli aggiornamenti di stato vengono gestiti direttamente in _start_dss_server
        pass
    
    def _stop_health_check_polling(self):
        """Arresta l'aggiornamento di stato del server DSS"""
        if self.dss_health_check_active:
            self.dss_health_check_active = False
            # Attendi che il thread termini (max 1 secondo)
            if self.dss_health_check_thread and self.dss_health_check_thread.is_alive():
                import time
                start_time = time.time()
                while self.dss_health_check_thread.is_alive() and (time.time() - start_time) < 1:
                    time.sleep(0.1)
            self.log_message("Aggiornamento di stato del server DSS arrestato")
    
    def _start_dss_server(self):
        """Avvia il server DSS"""
        url = self.dss_custom_url.get().strip()
        
        if not url:
            messagebox.showerror("Errore", "Inserire un URL valido per il server DSS")
            return
        
        # Verifica che l'URL sia ben formata
        host, port = self._parse_dss_url(url)
        if host is None or port is None:
            messagebox.showerror("Errore", "URL non valida. Formato atteso: https://host:8443")
            return
        
        # Verifica PRIMA se la porta è già occupata (per evitare di avviare un processo che si arresta subito)
        port_occupied = False
        try:
            port_occupied = self._is_port_occupied(host, port)
        except Exception:
            pass
        
        if port_occupied:
            # La porta è occupata - mostra messaggio e non avviare il server
            self.dss_server_status = "OFFLINE"
            self.dss_start_stop_button.config(text="Avvia", state="disabled")
            self.dss_status_button.config(text="OFFLINE", state="disabled", command=lambda: None)
            if self.dss_running_url_label:
                self.dss_running_url_label.config(
                    text=f"Server offline: {url} - porta occupata", 
                    foreground="red"
                )
            messagebox.showwarning("Porta Occupata", f"La porta {port} è già in uso.\n\nCambiare porta o arrestare il processo che sta utilizzando la porta.")
            self.log_message(f"Impossibile avviare server DSS - porta {port} occupata")
            return
        
        # Verifica che non ci sia già un server avviato (un solo server alla volta)
        if self.dss_server_process is not None:
            # Verifica se il processo è ancora in esecuzione
            try:
                if self.dss_server_process.poll() is None:
                    messagebox.showerror("Errore", "Un server DSS è già in esecuzione!\n\nArresta il server corrente prima di avviarne uno nuovo.")
                    return
                else:
                    # Il processo è terminato ma la variabile non è stata pulita
                    self.dss_server_process = None
                    if self.dss_servers:
                        self.dss_servers.clear()
            except Exception:
                # Errore - pulisci le variabili
                self.dss_server_process = None
                if self.dss_servers:
                    self.dss_servers.clear()
        
        # Trova il JAR del server
        jar_path = self._find_dss_jar()
        if not jar_path:
            messagebox.showerror("Errore", "JAR del server DSS non trovato!\n\nCerca uno di questi file:\n- installer/dss-validation-server-6.3.jar\n- dss-validation-server-6.3.jar\n- dss-server.jar\n- dss-validation-server.jar")
            return
        
        # Trova l'eseguibile Java della JDK 24
        java_exe = self._find_java_executable()
        if not java_exe:
            messagebox.showerror("Errore", "Eseguibile Java non trovato!\n\nCerca java.exe in:\n- installer/jdk-24/bin/java.exe\n- jdk-24/bin/java.exe\n- oppure assicurati che java sia nel PATH")
            return
        
        # Trova la directory lib per il classpath (le dipendenze sono specificate nel manifest)
        lib_dir = self._find_dss_lib()
        if not lib_dir:
            messagebox.showerror("Errore", "Directory lib non trovata!\n\nCerca la directory lib in:\n- installer/lib\n- lib")
            return
        
        # Avvia il server
        try:
            # Trova il path del cacerts nella JDK 24
            java_exe_path = Path(java_exe)
            # Il cacerts si trova in jdk-24/lib/security/cacerts
            cacerts_path = java_exe_path.parent.parent / "lib" / "security" / "cacerts"
            
            # Costruisci il classpath con tutti i JAR nella directory lib
            # Su Windows usa ; come separatore, su Unix usa :
            separator = ";" if sys.platform == "win32" else ":"
            
            # Costruisci il classpath con tutti i JAR nella directory lib + il JAR principale
            lib_path = Path(lib_dir)
            jar_files = [str(jar.absolute()) for jar in lib_path.glob("*.jar")]
            # Aggiungi il JAR principale al classpath
            jar_files.append(str(Path(jar_path).absolute()))
            classpath = separator.join(jar_files)
            
            # Leggi il manifest per trovare la classe principale
            import zipfile
            main_class = None
            try:
                with zipfile.ZipFile(jar_path, 'r') as jar:
                    manifest = jar.read('META-INF/MANIFEST.MF').decode('utf-8')
                    for line in manifest.split('\n'):
                        if line.startswith('Main-Class:'):
                            main_class = line.split(':', 1)[1].strip()
                            break
            except Exception as e:
                self.log_message(f"AVVISO: Impossibile leggere il manifest: {e}")
                # Fallback: usa la classe principale standard di Spring Boot
                main_class = "org.springframework.boot.loader.JarLauncher"
            
            if not main_class:
                main_class = "org.springframework.boot.loader.JarLauncher"
            
            # Costruisci il comando Java
            cmd = [java_exe]
            
            # Aggiungi il truststore corretto (cacerts della JDK 24)
            if cacerts_path.exists():
                cmd.extend([f"-Djavax.net.ssl.trustStore={cacerts_path.absolute()}"])
                self.log_message(f"TrustStore: {cacerts_path.absolute()}")
            else:
                self.log_message(f"AVVISO: TrustStore non trovato in {cacerts_path}")
            
            # Aggiungi il classpath con tutti i JAR
            cmd.extend(["-cp", classpath])
            
            # Aggiungi la classe principale
            cmd.append(main_class)
            
            # Aggiungi parametri per il server
            # Il server accetta parametri -h per l'host e -p per la porta
            # Il keystore è incluso nel JAR, non serve specificarlo esternamente
            server_port = 8443
            cmd.extend(["-h", host, "-p", str(server_port)])
            
            self.log_message(f"Avvio server DSS su {host}:{server_port}...")
            self.log_message(f"Java: {java_exe}")
            self.log_message(f"JAR: {jar_path}")
            self.log_message(f"Lib: {lib_dir}")
            self.log_message(f"Main-Class: {main_class}")
            # NON loggare il comando completo perché contiene la password del keystore
            
            # Salva l'URL del server avviato
            self.dss_server_url = url
            
            # Determina il path del file di log
            if getattr(sys, 'frozen', False):
                log_dir = Path(sys.executable).parent
            else:
                log_dir = Path(__file__).parent
            
            log_file_path = log_dir / "dss-server.log"
            
            # Apri il file di log in modalità append
            self.dss_log_file = open(log_file_path, 'a', encoding='utf-8', errors='replace')
            
            # Prepara i parametri per subprocess.Popen
            popen_kwargs = {
                'stdout': self.dss_log_file,
                'stderr': subprocess.STDOUT,  # Redirigi stderr nello stesso file
            }
            
            # Aggiungi flag specifici per Windows
            if sys.platform == "win32":
                # CREATE_NO_WINDOW nasconde la finestra della console
                popen_kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
            else:
                # Su Unix, crea una nuova sessione per il processo
                popen_kwargs['start_new_session'] = True
            
            # Avvia il processo in background con redirezione dei log
            process = subprocess.Popen(cmd, **popen_kwargs)
            
            # Salva il timestamp di avvio (per controllo 60 secondi)
            import time
            start_time = time.time()
            
            # Salva il processo nel dizionario dei server avviati
            self.dss_servers[url] = {
                'process': process,
                'start_time': start_time,
                'first_check_done': False,
                'log_file': self.dss_log_file
            }
            
            # Aggiorna le variabili per retrocompatibilità
            self.dss_server_process = process
            self.dss_server_start_time = start_time
            self.dss_first_check_done = False
            
            self.log_message(f"Log del server DSS salvati in: {log_file_path}")
            
            self.dss_server_url = url
            
            # Disabilita il bottone "Avvia" durante l'avvio - verrà abilitato quando lo stato diventa ONLINE
            self.dss_start_stop_button.config(text="Avvia", state="disabled")
            
            # Aggiorna il bottone "Stato" per indicare che il server si sta avviando
            self.dss_status_button.config(text="Avvio...", state="disabled", command=lambda: None)
            
            # Aggiorna la label con l'URL del server avviato
            if self.dss_running_url_label:
                self.dss_running_url_label.config(text=f"Server avviato: {url}", foreground="green")
            
            self.log_message(f"Server DSS avviato (PID: {process.pid})")
            
            # Verifica immediatamente se il processo è terminato (porta occupata)
            # Attendi un momento per permettere al processo di terminare se la porta è occupata
            import time
            # Controlla più volte per essere sicuri che il processo non si sia terminato
            process_terminated = False
            for i in range(5):  # Controlla 5 volte con intervalli di 200ms (totale 1 secondo)
                time.sleep(0.2)
                if process.poll() is not None:
                    process_terminated = True
                    break
            
            # Controlla se il processo è già terminato (porta occupata)
            if process_terminated or process.poll() is not None:
                # Il processo è terminato subito - probabilmente porta occupata
                self.log_message(f"Server DSS terminato immediatamente - verifica porta occupata")
                
                # Rimuovi dalla lista
                if url in self.dss_servers:
                    del self.dss_servers[url]
                self.dss_server_process = None
                self.dss_server_url = None
                
                # Chiudi il file di log
                if self.dss_log_file:
                    try:
                        self.dss_log_file.close()
                    except:
                        pass
                    self.dss_log_file = None
                
                # Verifica se la porta è occupata
                port_occupied = False
                try:
                    port_occupied = self._is_port_occupied(host, port)
                except Exception:
                    pass
                
                # Aggiorna lo stato e i bottoni
                self.dss_server_status = "OFFLINE"
                self.dss_start_stop_button.config(text="Avvia", state="disabled" if port_occupied else "normal")
                self.dss_status_button.config(text="OFFLINE", state="disabled", command=lambda: None)
                if self.dss_running_url_label:
                    if port_occupied:
                        self.dss_running_url_label.config(
                            text=f"Server offline: {url} - porta occupata", 
                            foreground="red"
                        )
                    else:
                        self.dss_running_url_label.config(
                            text=f"Server offline: {url}", 
                            foreground="red"
                        )
                
                if port_occupied:
                    self.log_message(f"Porta {port} occupata - cambiare porta")
                else:
                    self.log_message(f"Server terminato - verifica i log per dettagli")
                
                return  # Non avviare l'aggiornamento di stato se il processo è terminato
            
            # Il processo è ancora in esecuzione - procedi con l'attesa di 60 secondi
            self.log_message(f"Attesa 60 secondi per l'avvio completo del server...")
            
            # Ferma l'aggiornamento di stato precedente se attivo per un'altra URL
            if self.dss_health_check_active and self.dss_health_check_url != url:
                self.log_message(f"Arresto aggiornamento di stato precedente per {self.dss_health_check_url}")
                self._stop_health_check_polling()
            
            # Avvia l'aggiornamento di stato se non è già attivo per questa URL
            if not self.dss_health_check_active or self.dss_health_check_url != url:
                # Reset flag per il primo controllo
                self.dss_servers[url]['first_check_done'] = False
                
                # Attendi 60 secondi prima del primo controllo (per dare tempo al server di avviarsi)
                def start_status_checks_after_delay():
                    import time
                    time.sleep(60)
                    # Verifica che il server sia ancora nella lista e in esecuzione
                    if url in self.dss_servers:
                        server_info = self.dss_servers[url]
                        if server_info['process'] is not None:
                            try:
                                if server_info['process'].poll() is None:
                                    # Il processo è ancora in esecuzione - primo controllo dopo 60 secondi
                                    self.log_message(f"Primo aggiornamento di stato del server DSS (dopo 60 secondi)")
                                    self._check_dss_server_status(is_manual_check=False)
                                    # Marca che il primo controllo è stato fatto
                                    server_info['first_check_done'] = True
                                    self.dss_first_check_done = True
                                    
                                    # Attendi altri 30 secondi e fai il secondo controllo
                                    time.sleep(30)
                                    if url in self.dss_servers:
                                        server_info = self.dss_servers[url]
                                        if server_info['process'] is not None:
                                            try:
                                                if server_info['process'].poll() is None:
                                                    # Il processo è ancora in esecuzione - secondo controllo dopo altri 30 secondi
                                                    self.log_message(f"Secondo aggiornamento di stato del server DSS (dopo altri 30 secondi)")
                                                    self._check_dss_server_status(is_manual_check=False)
                                                else:
                                                    # Il processo è terminato durante il secondo controllo
                                                    if url in self.dss_servers:
                                                        del self.dss_servers[url]
                                                    if self.dss_server_url == url:
                                                        self.dss_server_process = None
                                                        self.dss_server_url = None
                                                    # Verifica se la porta è occupata
                                                    port_occupied = False
                                                    try:
                                                        port_occupied = self._is_port_occupied(host, port)
                                                    except Exception:
                                                        pass
                                                    # Aggiorna i bottoni e mostra messaggio
                                                    def update_buttons_after_second_check():
                                                        self.dss_start_stop_button.config(text="Avvia", state="disabled" if port_occupied else "normal")
                                                        self.dss_status_button.config(text="OFFLINE", state="disabled", command=lambda: None)
                                                        if self.dss_running_url_label:
                                                            if port_occupied:
                                                                self.dss_running_url_label.config(
                                                                    text=f"Server offline: {url} - porta occupata", 
                                                                    foreground="red"
                                                                )
                                                            else:
                                                                self.dss_running_url_label.config(
                                                                    text=f"Server offline: {url}", 
                                                                    foreground="red"
                                                                )
                                                    self.root.after(0, update_buttons_after_second_check)
                                            except Exception:
                                                # Errore durante il secondo controllo
                                                pass
                                else:
                                    # Il processo è terminato durante il primo controllo (probabilmente porta occupata) - rimuovi dalla lista
                                    if url in self.dss_servers:
                                        del self.dss_servers[url]
                                    if self.dss_server_url == url:
                                        self.dss_server_process = None
                                        self.dss_server_url = None
                                    # Verifica se la porta è occupata
                                    port_occupied = False
                                    try:
                                        port_occupied = self._is_port_occupied(host, port)
                                    except Exception:
                                        pass
                                    # Aggiorna i bottoni e mostra messaggio
                                    def update_buttons_after_process_terminated():
                                        self.dss_start_stop_button.config(text="Avvia", state="disabled" if port_occupied else "normal")
                                        self.dss_status_button.config(text="OFFLINE", state="disabled", command=lambda: None)
                                        if self.dss_running_url_label:
                                            if port_occupied:
                                                self.dss_running_url_label.config(
                                                    text=f"Server offline: {url} - porta occupata", 
                                                    foreground="red"
                                                )
                                            else:
                                                self.dss_running_url_label.config(
                                                    text=f"Server offline: {url}", 
                                                    foreground="red"
                                                )
                                    self.root.after(0, update_buttons_after_process_terminated)
                            except Exception:
                                # Errore - rimuovi dalla lista
                                if url in self.dss_servers:
                                    del self.dss_servers[url]
                                if self.dss_server_url == url:
                                    self.dss_server_process = None
                                    self.dss_server_url = None
                                # Verifica se la porta è occupata
                                port_occupied = False
                                try:
                                    port_occupied = self._is_port_occupied(host, port)
                                except Exception:
                                    pass
                                # Aggiorna i bottoni e mostra messaggio
                                def update_buttons_after_error():
                                    self.dss_start_stop_button.config(text="Avvia", state="disabled" if port_occupied else "normal")
                                    self.dss_status_button.config(text="OFFLINE", state="disabled", command=lambda: None)
                                    if self.dss_running_url_label:
                                        if port_occupied:
                                            self.dss_running_url_label.config(
                                                text=f"Server offline: {url} - porta occupata", 
                                                foreground="red"
                                            )
                                        else:
                                            self.dss_running_url_label.config(
                                                text=f"Server offline: {url}", 
                                                foreground="red"
                                            )
                                self.root.after(0, update_buttons_after_error)
                
                threading.Thread(target=start_status_checks_after_delay, daemon=True).start()
            
        except Exception as e:
            messagebox.showerror("Errore", f"Errore nell'avvio del server DSS:\n{str(e)}")
            self.log_message(f"Errore nell'avvio del server: {e}")
            
            # Chiudi il file di log se aperto
            if self.dss_log_file:
                try:
                    self.dss_log_file.close()
                except:
                    pass
                self.dss_log_file = None
            
            self.dss_server_process = None
    
    def _stop_dss_server(self, url=None):
        """Arresta il server DSS usando kill forzato con PID
        
        Args:
            url: URL del server da arrestare. Se None, arresta il server corrente.
        """
        # Determina quale server arrestare (un solo server alla volta)
        if url is None:
            url = self.dss_server_url
        
        if url is None:
            return
        
        # Verifica se c'è un server avviato (un solo server alla volta)
        if self.dss_server_process is None:
            # Nessun server avviato da noi - cerca se c'è un processo Java dss-validation-server in esecuzione
            # Questo può accadere se lo stato è ONLINE ma il server è stato avviato esternamente
            java_pid = self._find_java_dss_server_process()
            if java_pid is not None:
                # Trovato un processo Java dss-validation-server - terminarlo
                self.log_message(f"Trovato processo Java dss-validation-server esterno (PID: {java_pid}) - terminazione...")
                try:
                    if sys.platform == "win32":
                        # Su Windows, usa taskkill con /F (forzato) per terminare il processo e tutti i suoi figli
                        result = subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(java_pid)],
                            capture_output=True,
                            timeout=10,
                            check=False
                        )
                        if result.returncode == 0:
                            self.log_message(f"Processo Java dss-validation-server terminato (PID: {java_pid})")
                            # Aggiorna i bottoni dopo la terminazione
                            def update_after_external_stop():
                                self.dss_status_button.config(text="Stato", state="normal", command=self._on_status_button_click)
                                self.dss_start_stop_button.config(text="Avvia", state="normal")
                                if self.dss_running_url_label:
                                    self.dss_running_url_label.config(text="", foreground="gray")
                            self.root.after(0, update_after_external_stop)
                            # Forza una verifica dello stato dopo l'arresto
                            def verify_after_external_stop():
                                import time
                                time.sleep(2)
                                self._check_dss_server_status(is_manual_check=False)
                            threading.Thread(target=verify_after_external_stop, daemon=True).start()
                        else:
                            self.log_message(f"Errore durante la terminazione del processo (returncode: {result.returncode})")
                            if result.stderr:
                                self.log_message(f"Errore: {result.stderr.decode('utf-8', errors='ignore')}")
                    else:
                        # Su Unix, usa kill
                        result = subprocess.run(
                            ["kill", "-9", str(java_pid)],
                            capture_output=True,
                            timeout=5,
                            check=False
                        )
                        if result.returncode == 0:
                            self.log_message(f"Processo Java dss-validation-server terminato (PID: {java_pid})")
                            # Aggiorna i bottoni dopo la terminazione
                            def update_after_external_stop():
                                self.dss_status_button.config(text="Stato", state="normal", command=self._on_status_button_click)
                                self.dss_start_stop_button.config(text="Avvia", state="normal")
                                if self.dss_running_url_label:
                                    self.dss_running_url_label.config(text="", foreground="gray")
                            self.root.after(0, update_after_external_stop)
                            # Forza una verifica dello stato dopo l'arresto
                            def verify_after_external_stop():
                                import time
                                time.sleep(2)
                                self._check_dss_server_status(is_manual_check=False)
                            threading.Thread(target=verify_after_external_stop, daemon=True).start()
                except Exception as e:
                    self.log_message(f"Errore durante la terminazione del processo Java esterno: {e}")
            return
        
        # Verifica se il processo è ancora in esecuzione
        try:
            if self.dss_server_process.poll() is not None:
                # Il processo è già terminato
                self.dss_server_process = None
                self.dss_server_url = None
                if self.dss_servers:
                    self.dss_servers.clear()
                return
        except Exception:
            # Errore - pulisci le variabili
            self.dss_server_process = None
            self.dss_server_url = None
            if self.dss_servers:
                self.dss_servers.clear()
            return
        
        process = self.dss_server_process
        
        try:
            pid = process.pid
            self.log_message(f"Arresto server DSS su {url} (PID: {pid})...")
            
            # Ferma l'aggiornamento di stato PRIMA di terminare il processo
            self._stop_health_check_polling()
            
            # Usa sempre kill forzato con PID
            self.log_message("Arresto del server...")
            if sys.platform == "win32":
                # Su Windows, usa taskkill con /F (forzato) per terminare il processo e tutti i suoi figli
                try:
                    result = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], 
                                          capture_output=True, timeout=10, check=False)
                    if result.returncode != 0:
                        # Se taskkill fallisce, prova con kill diretto
                        self.log_message(f"taskkill fallito (returncode: {result.returncode}), provo con kill diretto...")
                        if result.stderr:
                            self.log_message(f"Errore taskkill: {result.stderr.decode('utf-8', errors='ignore')}")
                        try:
                            process.kill()
                            process.wait(timeout=5)  # Timeout aumentato per dare tempo al processo di terminare anche durante l'avvio
                        except:
                            pass
                except Exception as e:
                    self.log_message(f"Errore con taskkill: {e}, provo con kill diretto...")
                    try:
                        process.kill()
                        process.wait(timeout=5)  # Timeout aumentato per dare tempo al processo di terminare anche durante l'avvio
                    except:
                        pass
            else:
                # Su Unix, forza la terminazione con SIGKILL
                try:
                    process.kill()
                    process.wait(timeout=5)  # Timeout aumentato per dare tempo al processo di terminare anche durante l'avvio
                except:
                    pass
        except Exception as e:
            self.log_message(f"Errore durante la terminazione del processo: {e}")
            # Prova comunque a killare il processo
            try:
                process.kill()
                process.wait(timeout=5)  # Timeout aumentato per dare tempo al processo di terminare anche durante l'avvio
            except:
                pass
            
            # Verifica che il processo sia effettivamente terminato
            try:
                # Controlla lo stato del processo
                if process.poll() is None:
                    # Il processo è ancora in esecuzione, termina il server
                    self.log_message("Terminando il server...")
                    process.kill()
                    process.wait(timeout=5)  # Timeout aumentato per dare tempo al processo di terminare anche durante l'avvio
            except:
                pass
            
            self.log_message(f"Server DSS arrestato su {url}")
            
            # Chiudi il file di log se aperto
            if hasattr(self, 'dss_log_file') and self.dss_log_file:
                try:
                    self.dss_log_file.close()
                except:
                    pass
                self.dss_log_file = None
            
            # Rimuovi dal dizionario (un solo server alla volta)
            if self.dss_servers:
                self.dss_servers.clear()
            
            # Aggiorna lo stato e i bottoni IMMEDIATAMENTE
            self.dss_server_process = None
            self.dss_server_url = None
            self.dss_server_start_time = None  # Pulisci il timestamp di avvio
            self.dss_first_check_done = False  # Reset flag per il primo controllo
            self.dss_server_status = "UNKNOWN"  # Imposta a UNKNOWN per forzare la verifica
            
            # Aggiorna i bottoni in modo thread-safe - il bottone Stato torna a essere cliccabile
            # IMPORTANTE: questo deve essere fatto IMMEDIATAMENTE, non dopo la verifica
            def update_status_button():
                self.dss_status_button.config(text="Stato", state="normal", command=self._on_status_button_click)
            
            # Disabilita il bottone "Avvia" durante l'arresto - verrà abilitato quando lo stato diventa OFFLINE
            def update_start_stop_button():
                self.dss_start_stop_button.config(text="Avvia", state="disabled")
            
            def update_running_url_label():
                # Pulisci la label quando il server viene arrestato
                if self.dss_running_url_label:
                    self.dss_running_url_label.config(text="", foreground="gray")
            
            self.root.after(0, update_status_button)
            self.root.after(0, update_start_stop_button)
            self.root.after(0, update_running_url_label)
            
            # Forza una verifica dello stato dopo l'arresto per aggiornare i bottoni
            # Attendi un po' per assicurarsi che il processo sia completamente terminato
            def verify_after_stop():
                import time
                time.sleep(2)  # Attendi 2 secondi per assicurarsi che il processo sia terminato
                # Verifica lo stato - dovrebbe fallire e mostrare OFFLINE, abilitando "Avvia"
                self._check_dss_server_status(is_manual_check=False)
            
            threading.Thread(target=verify_after_stop, daemon=True).start()
            
        except Exception as e:
            self.log_message(f"Errore nell'arresto del server: {e}")
            self.dss_server_process = None
    
    def _terminate_java_process_by_pid(self, pid):
        """Termina un processo Java dato il PID con timeout di 3 secondi
        
        Args:
            pid: PID del processo da terminare
            
        Returns:
            bool: True se il processo è stato terminato con successo, False altrimenti
        """
        try:
            if sys.platform == "win32":
                # Su Windows, usa taskkill con /F (forzato) per terminare il processo e tutti i suoi figli
                result = subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    capture_output=True,
                    timeout=3,
                    check=False
                )
                return result.returncode == 0
            else:
                # Su Unix, usa kill -9
                result = subprocess.run(
                    ["kill", "-9", str(pid)],
                    capture_output=True,
                    timeout=3,
                    check=False
                )
                return result.returncode == 0
        except Exception:
            return False
    
    def _stop_dss_server_sync(self):
        """Arresta il server DSS in modo sincrono (usato durante la chiusura dell'applicazione)
        
        Questo metodo termina il processo e attende che sia effettivamente terminato
        prima di restituire il controllo. Non aggiorna l'UI perché viene chiamato durante la chiusura.
        """
        if self.dss_server_process is None:
            return
        
        process = self.dss_server_process
        url = self.dss_server_url or "server DSS"
        
        try:
            pid = process.pid
            self.log_message(f"Arresto server DSS su {url} (PID: {pid})...")
            
            # Ferma l'aggiornamento di stato PRIMA di terminare il processo
            self._stop_health_check_polling()
            
            # Termina il processo
            if sys.platform == "win32":
                # Su Windows, usa taskkill con /F (forzato) per terminare il processo e tutti i suoi figli
                try:
                    result = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], 
                                          capture_output=True, timeout=3, check=False)
                    if result.returncode != 0:
                        # Se taskkill fallisce, prova con kill diretto
                        self.log_message(f"taskkill fallito (returncode: {result.returncode}), provo con kill diretto...")
                        try:
                            process.kill()
                            process.wait(timeout=3)
                        except:
                            pass
                except Exception as e:
                    self.log_message(f"Errore con taskkill: {e}, provo con kill diretto...")
                    try:
                        process.kill()
                        process.wait(timeout=3)
                    except:
                        pass
            else:
                # Su Unix, forza la terminazione con SIGKILL
                try:
                    process.kill()
                    process.wait(timeout=3)
                except:
                    pass
            
            # Verifica che il processo sia effettivamente terminato
            import time
            max_wait_time = 3  # Massimo 3 secondi di attesa
            start_time = time.time()
            
            while process.poll() is None and (time.time() - start_time) < max_wait_time:
                time.sleep(0.1)
            
            if process.poll() is None:
                # Il processo è ancora in esecuzione dopo il timeout, forza la terminazione
                self.log_message("Processo ancora in esecuzione dopo timeout, terminazione forzata...")
                try:
                    process.kill()
                    process.wait(timeout=1)
                except:
                    pass
            
            # Verifica finale che il processo sia terminato
            if process.poll() is None:
                self.log_message("AVVISO: Il processo potrebbe non essere stato completamente terminato")
            else:
                self.log_message(f"Server DSS arrestato con successo su {url}")
            
            # Chiudi il file di log se aperto
            if hasattr(self, 'dss_log_file') and self.dss_log_file:
                try:
                    self.dss_log_file.close()
                except:
                    pass
                self.dss_log_file = None
            
            # Pulisci le variabili
            self.dss_server_process = None
            self.dss_server_url = None
            if self.dss_servers:
                self.dss_servers.clear()
                
        except Exception as e:
            self.log_message(f"Errore durante la terminazione del processo: {e}")
            # Prova comunque a killare il processo
            try:
                process.kill()
                process.wait(timeout=3)
            except:
                pass
            self.dss_server_process = None
    
    def _on_closing(self):
        """Handler chiamato quando l'utente chiude la finestra"""
        # Nessuna azione necessaria - il server non viene gestito dalla GUI
        self.root.destroy()
    
    def _cleanup_on_exit(self):
        """Handler chiamato quando l'applicazione viene terminata (anche con kill)"""
        # Nessuna azione necessaria - il server non viene gestito dalla GUI
        pass
    
    def _toggle_dss_server(self):
        """Funzione rimossa - il server non viene più gestito dalla GUI"""
        # Questa funzione non è più utilizzata - il server deve essere avviato manualmente
        pass
    
    def create_section(self, parent, title, row):
        """Crea una sezione con titolo"""
        separator = ttk.Separator(parent, orient='horizontal')
        separator.grid(row=row, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(10, 5))
        
        label = ttk.Label(parent, text=title, font=self.fonts['heading'])
        label.grid(row=row, column=0, sticky=tk.W, pady=(5, 10))
    
    def browse_input_dir(self):
        """Seleziona cartella input con preview dei file"""
        # Crea un dialog personalizzato che mostra i file ma permette di selezionare la cartella
        self._show_folder_browser(
            title="Seleziona cartella con file firmati",
            initial_dir=self.input_dir.get() if self.input_dir.get() else ".",
            file_extensions=["*.pdf", "*.p7m", "*.p7s"],
            callback=self._on_input_folder_selected
        )
    
    
    def browse_download_dir(self):
        """Seleziona cartella download con preview dei file"""
        # Crea un dialog personalizzato che mostra i file ma permette di selezionare la cartella
        self._show_folder_browser(
            title="Seleziona cartella per i download",
            initial_dir=self.download_dir.get() if self.download_dir.get() else ".",
            file_extensions=["*.pdf", "*.json"],
            callback=self._on_download_folder_selected
        )
    
    def _show_folder_browser(self, title, initial_dir, file_extensions, callback):
        """Mostra un dialog personalizzato per selezionare cartelle con preview dei file"""
        # Crea una finestra di dialogo
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.geometry("600x500")
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Centra la finestra
        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() // 2) - (600 // 2)
        y = (dialog.winfo_screenheight() // 2) - (500 // 2)
        dialog.geometry(f"600x500+{x}+{y}")
        
        # Frame principale
        main_frame = ttk.Frame(dialog, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # Label per la directory corrente
        current_dir_label = ttk.Label(main_frame, text="Directory corrente:", font=self.fonts['heading'])
        current_dir_label.pack(anchor=tk.W, pady=(0, 5))
        
        current_dir_var = tk.StringVar(value=initial_dir)
        current_dir_entry = ttk.Entry(main_frame, textvariable=current_dir_var, width=70, font=self.fonts['normal'])
        current_dir_entry.pack(fill=tk.X, pady=(0, 10))
        
        # Frame per i pulsanti di navigazione
        nav_frame = ttk.Frame(main_frame)
        nav_frame.pack(fill=tk.X, pady=(0, 10))
        
        ttk.Button(nav_frame, text="Sfoglia...", command=lambda: self._browse_for_folder(dialog, current_dir_var, file_listbox, file_extensions)).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(nav_frame, text="Aggiorna", command=lambda: self._refresh_file_list(current_dir_var.get(), file_listbox, file_extensions)).pack(side=tk.LEFT, padx=(0, 5))
        
        # Label per i file trovati
        files_label = ttk.Label(main_frame, text="File trovati:", font=self.fonts['heading'])
        files_label.pack(anchor=tk.W, pady=(10, 5))
        
        # Listbox per i file
        file_frame = ttk.Frame(main_frame)
        file_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        
        file_listbox = tk.Listbox(file_frame, font=self.fonts['log'], height=15)
        file_scrollbar = ttk.Scrollbar(file_frame, orient=tk.VERTICAL, command=file_listbox.yview)
        file_listbox.configure(yscrollcommand=file_scrollbar.set)
        
        file_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        file_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # Frame per i pulsanti di azione
        action_frame = ttk.Frame(main_frame)
        action_frame.pack(fill=tk.X, pady=(10, 0))
        
        # Pulsante principale più visibile
        select_btn = ttk.Button(action_frame, text="SELEZIONA QUESTA CARTELLA", 
                                command=lambda: self._select_folder(dialog, current_dir_var.get(), callback))
        select_btn.pack(side=tk.LEFT, padx=(0, 10))
        
        # Pulsante per navigare
        browse_btn = ttk.Button(action_frame, text="Sfoglia...", 
                               command=lambda: self._browse_for_folder(dialog, current_dir_var, file_listbox, file_extensions))
        browse_btn.pack(side=tk.LEFT, padx=(0, 10))
        
        # Pulsante annulla
        cancel_btn = ttk.Button(action_frame, text="Annulla", command=dialog.destroy)
        cancel_btn.pack(side=tk.LEFT)
        
        # Carica i file iniziali
        self._refresh_file_list(initial_dir, file_listbox, file_extensions)
        
        # Bind per doppio click sui file (per navigare nelle sottocartelle)
        file_listbox.bind('<Double-1>', lambda e: self._on_file_double_click(current_dir_var, file_listbox, file_extensions))
        
        # Bind per Enter per confermare la selezione
        dialog.bind('<Return>', lambda e: self._select_folder(dialog, current_dir_var.get(), callback))
        select_btn.focus_set()  # Focus sul pulsante principale
    
    def _browse_for_folder(self, dialog, current_dir_var, file_listbox, file_extensions):
        """Apre il dialog standard per selezionare una cartella"""
        folder = filedialog.askdirectory(
            title="Seleziona cartella",
            initialdir=current_dir_var.get()
        )
        if folder:
            current_dir_var.set(folder)
            self._refresh_file_list(folder, file_listbox, file_extensions)
    
    def _refresh_file_list(self, directory, file_listbox, file_extensions):
        """Aggiorna la lista dei file nella directory"""
        file_listbox.delete(0, tk.END)
        
        try:
            path = Path(directory)
            if not path.exists():
                file_listbox.insert(tk.END, "Directory non trovata")
                return
            
            # Aggiungi le sottocartelle
            for item in sorted(path.iterdir()):
                if item.is_dir():
                    file_listbox.insert(tk.END, f"{item.name}/")
            
            # Aggiungi i file che corrispondono alle estensioni
            files_found = []
            for ext in file_extensions:
                files_found.extend(path.glob(ext))
            
            for file in sorted(files_found):
                if file.is_file():
                    file_listbox.insert(tk.END, f"{file.name}")
            
            if not files_found:
                file_listbox.insert(tk.END, "Nessun file trovato con le estensioni specificate")
                
        except Exception as e:
            file_listbox.insert(tk.END, f"Errore: {str(e)}")
    
    def _on_file_double_click(self, current_dir_var, file_listbox, file_extensions):
        """Gestisce il doppio click sui file/cartelle"""
        selection = file_listbox.curselection()
        if not selection:
            return
        
        item = file_listbox.get(selection[0])
        if item.endswith("/"):
            # È una cartella, naviga dentro
            folder_name = item.rstrip("/")
            new_path = Path(current_dir_var.get()) / folder_name
            current_dir_var.set(str(new_path))
            self._refresh_file_list(str(new_path), file_listbox, file_extensions)
    
    def _select_folder(self, dialog, folder_path, callback):
        """Seleziona la cartella corrente e chiude il dialog"""
        if folder_path and Path(folder_path).exists():
            callback(folder_path)
            dialog.destroy()
        else:
            messagebox.showerror("Errore", "Seleziona una cartella valida")
    
    def _on_input_folder_selected(self, folder_path):
        """Callback per la selezione della cartella input"""
        self.input_dir.set(folder_path)
        self.log_message(f"Cartella input selezionata: {folder_path}")
        
        # Mostra i file nella cartella selezionata
        try:
            path = Path(folder_path)
            files = list(path.glob("*.pdf")) + list(path.glob("*.p7m")) + list(path.glob("*.p7s"))
            if files:
                self.log_message(f"   File trovati: {len(files)}")
                for file in files[:5]:  # Mostra solo i primi 5 file
                    self.log_message(f"      - {file.name}")
                if len(files) > 5:
                    self.log_message(f"      ... e altri {len(files) - 5} file")
            else:
                self.log_message("   Nessun file .pdf/.p7m/.p7s trovato")
        except Exception as e:
            self.log_message(f"   Errore nel leggere la cartella: {e}")
    
    def _on_download_folder_selected(self, folder_path):
        """Callback per la selezione della cartella download"""
        self.download_dir.set(folder_path)
        self.log_message(f"Cartella download selezionata: {folder_path}")
        
        # Mostra i file esistenti nella cartella download
        try:
            path = Path(folder_path)
            existing_files = list(path.glob("*.pdf")) + list(path.glob("*.json"))
            if existing_files:
                self.log_message(f"   File esistenti: {len(existing_files)}")
                for file in existing_files[:3]:  # Mostra solo i primi 3 file
                    self.log_message(f"      - {file.name}")
                if len(existing_files) > 3:
                    self.log_message(f"      ... e altri {len(existing_files) - 3} file")
            else:
                self.log_message("   Cartella vuota")
        except Exception as e:
            self.log_message(f"   Errore nel leggere la cartella: {e}")

    def _setup_logging_handler(self):
        """Configura un handler di logging personalizzato per mostrare i log nella GUI e salvarli su file"""
        # Determina la directory per i log
        if getattr(sys, 'frozen', False):
            log_dir = Path(sys.executable).parent / "Logs"
        else:
            log_dir = Path(__file__).parent / "Logs"
        
        log_dir.mkdir(exist_ok=True)
        
        # Crea il nome del file di log con timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_file_path = log_dir / f"gui_log_{timestamp}.log"
        
        # Crea l'handler per file
        file_handler = logging.FileHandler(log_file_path, encoding='utf-8', mode='a')
        file_handler.setLevel(logging.INFO)
        file_formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        file_handler.setFormatter(file_formatter)
        
        # Crea l'handler personalizzato per la GUI
        gui_handler = GUILogHandler(self)
        gui_handler.setLevel(logging.INFO)
        
        # Formato semplice per i messaggi (senza timestamp doppio)
        formatter = logging.Formatter('%(message)s')  # Solo il messaggio, senza livello
        gui_handler.setFormatter(formatter)
        
        # Rimuovi handler console dal root logger per evitare duplicazioni
        root_logger = logging.getLogger()
        # Rimuovi solo gli StreamHandler (console) ma mantieni altri handler
        for handler in root_logger.handlers[:]:
            if isinstance(handler, logging.StreamHandler) and not isinstance(handler, GUILogHandler):
                root_logger.removeHandler(handler)
        
        # Aggiungi l'handler SOLO ai logger specifici, NON al logger root
        # per evitare duplicazioni con i console handler già esistenti
        
        # Logger per DSS
        dss_logger = logging.getLogger('dss_batch_verifier')
        # Rimuovi TUTTI gli handler esistenti per evitare duplicazioni
        dss_logger.handlers.clear()
        dss_logger.addHandler(gui_handler)
        dss_logger.addHandler(file_handler)
        dss_logger.setLevel(logging.INFO)
        dss_logger.propagate = False  # Non propagare al root logger per evitare duplicazioni
        
        # Logger per PosteCert rimosso - solo DSS supportato
        
        # Logger per digital_signature_utils
        utils_logger = logging.getLogger('digital_signature_utils')
        # Rimuovi TUTTI gli handler esistenti per evitare duplicazioni
        utils_logger.handlers.clear()
        utils_logger.addHandler(gui_handler)
        utils_logger.addHandler(file_handler)
        utils_logger.setLevel(logging.INFO)
        utils_logger.propagate = False  # Non propagare al root logger per evitare duplicazioni
        
        # Logger principale per la GUI
        gui_logger = logging.getLogger('digital_signature_validator_gui')
        gui_logger.handlers.clear()
        gui_logger.addHandler(gui_handler)
        gui_logger.addHandler(file_handler)
        gui_logger.setLevel(logging.INFO)
        gui_logger.propagate = False
        
        # Salva il percorso del file di log per riferimento
        self.gui_log_file_path = log_file_path

    def log_message(self, message):
        """Aggiunge un messaggio al log della GUI e al file di log"""
        # Scrivi direttamente nella GUI
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, f"[{timestamp}] {message}\n")
        self.log_text.config(state=tk.DISABLED)
        self.log_text.see(tk.END)
        
        # Scrivi anche direttamente nel file di log (senza passare dal logger per evitare duplicazioni)
        if hasattr(self, 'gui_log_file_path') and self.gui_log_file_path:
            try:
                log_timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                with open(self.gui_log_file_path, 'a', encoding='utf-8') as f:
                    f.write(f"{log_timestamp} - digital_signature_validator_gui - INFO - {message}\n")
            except Exception:
                pass  # Ignora errori di scrittura file
    
    def validate_inputs(self):
        """Valida gli input dell'utente"""
        # Cartella input è OBBLIGATORIA
        if not self.input_dir.get():
            messagebox.showerror("Errore", "CARTELLA INPUT OBBLIGATORIA\n\nSeleziona una cartella contenente file firmati (.pdf, .p7m, .p7s)")
            return False
        
        if not os.path.exists(self.input_dir.get()):
            messagebox.showerror("Errore", "CARTELLA INPUT NON TROVATA\n\nLa cartella selezionata non esiste più")
            return False
        
        # Verifica che la cartella input contenga file supportati (ricerca ricorsiva con filtraggio)
        try:
            files = self._check_files_recursively(self.input_dir.get())
            if not files:
                folder_filter_msg = ""
                if self.enable_folder_filter.get():
                    folder_filter_msg = f"\n\nFiltraggio cartelle attivo con regex: {self.folder_regex.get()}"
                messagebox.showerror("Errore", f"NESSUN FILE SUPPORTATO\n\nLa cartella non contiene file .pdf, .p7m o .p7s{folder_filter_msg}")
                return False
        except Exception as e:
            messagebox.showerror("Errore", f"ERRORE LETTURA CARTELLA\n\nImpossibile leggere la cartella: {e}")
            return False
        
        # Cartella download - crea se non esiste
        if not self.download_dir.get():
            messagebox.showerror("Errore", "CARTELLA DESTINAZIONE MANCANTE\n\nSeleziona una cartella per i download")
            return False
        
        # Crea la cartella download se non esiste
        try:
            Path(self.download_dir.get()).mkdir(parents=True, exist_ok=True)
        except Exception as e:
            messagebox.showerror("Errore", f"ERRORE CREAZIONE CARTELLA\n\nImpossibile creare la cartella destinazione: {e}")
            return False
        
        return True
    
    def start_validation(self):
        """Avvia il processo di validazione"""
        if not self.validate_inputs():
            return
        
        self.is_running = True
        self.start_button.config(state="disabled")
        self.stop_button.config(state="normal")
        self.progress.start()
        
        # Avvia la validazione in un thread separato
        self.validation_thread = threading.Thread(target=self.run_validation)
        self.validation_thread.daemon = True
        self.validation_thread.start()
    
    def stop_validation(self):
        """Ferma il processo di validazione"""
        self.is_running = False
        self.log_message("Fermata richiesta dall'utente...")
    
    def _check_files_recursively(self, directory_path):
        """Controlla ricorsivamente la presenza di file PDF e P7M nella directory con filtraggio cartelle"""
        try:
            from pathlib import Path
            import os
            
            directory = Path(directory_path)
            if not directory.exists():
                self.log_message(f"Directory non trovata: {directory_path}")
                return []
            
            self.log_message(f"Controllo directory: {directory_path}")
            
            # Estensioni supportate
            supported_extensions = ['.pdf', '.p7m', '.p7s']
            found_files = []
            
            # Controlla se il filtraggio cartelle è abilitato
            folder_filter_enabled = self.enable_folder_filter.get()
            folder_regex = self.folder_regex.get() if folder_filter_enabled else None
            
            if folder_filter_enabled:
                self.log_message(f"Filtraggio cartelle abilitato con regex: {folder_regex}")
                try:
                    # Compila la regex per il filtraggio
                    folder_pattern = re.compile(folder_regex)
                except re.error as e:
                    self.log_message(f"Errore nella regex: {e}")
                    self.log_message("   Disabilito il filtraggio cartelle")
                    folder_filter_enabled = False
            
            # Ricerca ricorsiva con filtraggio cartelle
            if folder_filter_enabled:
                # Naviga ricorsivamente ma filtra le cartelle
                directory_path = Path(directory)
                root_dir_name = directory_path.name
                
                # Controlla se la cartella root matcha la regex
                # Usa search invece di match per permettere pattern più flessibili
                root_matches = folder_pattern.search(root_dir_name) is not None
                
                # Log di debug per capire perché non matcha
                if not root_matches:
                    self.log_message(f"   DEBUG: Cartella root '{root_dir_name}' non matcha regex '{folder_regex}'")
                
                if root_matches:
                    self.log_message(f"   Cartella root inclusa (match regex): {root_dir_name}")
                    # Cerca file nella root se matcha
                    for file in directory_path.iterdir():
                        if file.is_file() and file.suffix.lower() in supported_extensions:
                            found_files.append(file)
                else:
                    # Cartella root non matchata - NON processare i file qui
                    # ma continua a navigare nelle sottocartelle
                    self.log_message(f"   Cartella root esclusa (non match regex): {root_dir_name} - continuo a navigare sottocartelle")
                
                # Naviga ricorsivamente nelle sottocartelle
                # IMPORTANTE: Non scartare la cartella parent se non matcha, ma continua a navigare
                # nelle sottocartelle per cercare cartelle che matchano la regex
                directory_normalized = Path(directory).resolve()
                self.log_message(f"   DEBUG: Inizio navigazione sottocartelle da: {directory_normalized}")
                
                for root, dirs, files in os.walk(directory):
                    root_path = Path(root).resolve()
                    current_dir_name = root_path.name
                    
                    # Salta la root (già controllata sopra) - ma continua a navigare nelle sottocartelle
                    if root_path == directory_normalized:
                        # NON filtrare le sottocartelle della root - naviga tutte le sottocartelle
                        # per trovare cartelle che matchano in profondità
                        # dirs rimane invariato per continuare la navigazione
                        self.log_message(f"   DEBUG: Root trovata, continuo con {len(dirs)} sottocartelle: {dirs[:5]}...")
                        continue
                    
                    # Controlla se la cartella corrente matcha la regex
                    dir_matches = folder_pattern.search(current_dir_name) is not None
                    
                    # Log di debug per capire perché non matcha
                    if not dir_matches:
                        self.log_message(f"   DEBUG: Cartella '{current_dir_name}' non matcha regex '{folder_regex}'")
                    
                    if dir_matches:
                        # Cartella matchata - processa i file in questa cartella
                        self.log_message(f"   Cartella inclusa (match regex): {current_dir_name}")
                        for file in files:
                            file_path = root_path / file
                            if file_path.is_file() and file_path.suffix.lower() in supported_extensions:
                                found_files.append(file_path)
                    else:
                        # Cartella non matchata - NON processare i file qui
                        # ma continua a navigare nelle sottocartelle (dirs rimane invariato)
                        self.log_message(f"   Cartella esclusa (non match regex): {current_dir_name} - continuo a navigare sottocartelle")
                    
                    # NON filtrare le sottocartelle - continua a navigare tutte le sottocartelle
                    # indipendentemente dal fatto che matchino o meno
                    # dirs rimane invariato per navigare tutte le sottocartelle
            else:
                # Ricerca ricorsiva normale senza filtraggio
                for ext in supported_extensions:
                    pattern = f"**/*{ext}"
                    files = list(directory.glob(pattern))
                    self.log_message(f"Trovati {len(files)} file con estensione {ext}")
                    found_files.extend(files)
            
            # Filtra solo i file (non le directory)
            found_files = [f for f in found_files if f.is_file()]
            
            # Log finale per debug
            if folder_filter_enabled:
                self.log_message(f"DEBUG: Totale file trovati con filtraggio: {len(found_files)}")
                if len(found_files) == 0:
                    self.log_message(f"   Nessun file trovato - verifica che la regex '{folder_regex}' matchi i nomi delle cartelle")
                    self.log_message(f"   Suggerimento: La regex dovrebbe matchare il NOME della cartella, non il percorso completo")
            
            self.log_message(f"Totale file supportati trovati: {len(found_files)}")
            
            return found_files
            
        except Exception as e:
            self.log_message(f"Errore durante il controllo ricorsivo: {e}")
            return []
    
    def run_validation(self):
        """Esegue la validazione in background"""
        try:
            self.log_message("Avvio validazione batch delle firme digitali...")
            
            # Prepara i parametri
            input_path = self.input_dir.get()
            download_path = self.download_dir.get() if self.download_dir.get() else None
            
            # Controllo ricorsivo preliminare per verificare la presenza di file PDF/P7M
            self.log_message("Controllo ricorsivo dei file nella directory...")
            found_files = self._check_files_recursively(input_path)
            if not found_files:
                self.log_message("ATTENZIONE: Nessun file supportato trovato nella directory specificata")
                self.log_message("Verifica che la directory contenga file con estensioni .pdf, .p7m o .p7s")
                self.log_message("La ricerca è ricorsiva e include tutte le sottodirectory")
                return
            else:
                self.log_message(f"Trovati {len(found_files)} file da processare")
                for file_path in found_files[:5]:  # Mostra i primi 5 file
                    self.log_message(f"  - {Path(file_path).name}")
                if len(found_files) > 5:
                    self.log_message(f"  ... e altri {len(found_files) - 5} file")
            
            # Crea cartella Logs accanto all'eseguibile per evitare problemi di permessi
            import sys
            if getattr(sys, 'frozen', False):
                # Eseguibile PyInstaller
                exe_dir = Path(sys.executable).parent
            else:
                # Script Python normale
                exe_dir = Path(__file__).parent
            
            logs_dir = exe_dir / "Logs"
            logs_dir.mkdir(exist_ok=True)
            self.log_message(f"Cartella Logs creata: {logs_dir}")
            
            # Determina la modalità di validazione
            validation_mode = self.validation_mode.get()
            
            # Usa solo DSSBatchVerifier (PosteCert rimosso)
            validator_type = self.validator_url.get()
            
            # Usa DSSBatchVerifier per DSS
            verifier = DSSBatchVerifier(
                server_url=self.get_clean_validator_url(),
                debug_mode=False,
                verification_date=None,  # Sarà gestito dalla modalità
                delay_between_requests=self.delay_seconds.get(),
                naming_pattern=self.naming_pattern.get()
            )
            # Imposta il tipo di report selezionato
            verifier.report_type = self.dss_report_type.get()
            
            if "DSS" in validator_type:
                # Logica per DSSBatchVerifier
                self.log_message("Usando DSSBatchVerifier")
                
                if validation_mode == "auto":
                    self.log_message("Modalità: estrazione automatica data di firma")
                    recursive_value = True
                    self.log_message(f"Ricerca ricorsiva: {'Abilitata' if recursive_value else 'Disabilitata'}")
                    result = verifier.verify_directory(
                        input_dir=input_path,
                        download_dir=download_path,
                        recursive=recursive_value,
                        smart_retry=True,
                        folder_filter_regex=self.folder_regex.get() if self.enable_folder_filter.get() else None
                    )
                else:  # manual
                    self.log_message("Modalità: data di verifica specifica")
                    verification_date_str = self.verification_date.get()
                    try:
                        verification_date = datetime.strptime(verification_date_str, "%Y-%m-%d")
                        verifier.verification_date = verification_date
                        self.log_message(f"Data di validazione impostata: {verification_date.strftime('%Y-%m-%d')} (00:00:00)")
                        self.log_message(f"La validazione verrà effettuata usando questa data per tutti i file")
                    except ValueError:
                        self.log_message(f"Errore: formato data non valido '{verification_date_str}'. Usa YYYY-MM-DD")
                        return
                    
                    recursive_value = True
                    self.log_message(f"Ricerca ricorsiva: {'Abilitata' if recursive_value else 'Disabilitata'}")
                    result = verifier.verify_directory(
                        input_dir=input_path,
                        download_dir=download_path,
                        recursive=recursive_value,
                        smart_retry=True,
                        folder_filter_regex=self.folder_regex.get() if self.enable_folder_filter.get() else None
                    )
            else:
                # Solo DSS supportato - questo branch non dovrebbe mai essere raggiunto
                self.log_message("ERRORE: Solo DSS è supportato in questa versione semplificata")
                return
            
            if result:
                self.log_message(f"Validazione completata!")
                # Gestisce sia List[Dict] che Dict
                if isinstance(result, list):
                    # Classifica i risultati in modo unificato per entrambi i verificatori
                    total_files = len(result)
                    
                    # Conta i file scartati perché non firmati digitalmente (NON sono errori di validazione)
                    # Include sia i file con success=False che success=True ma con validation_status == 'File non firmato'
                    skipped_not_signed = sum(1 for r in result if 
                                           (r.get('error', '') == 'File non firmato digitalmente' or 
                                            r.get('validation_status') == 'File non firmato'))
                    
                    # Conta i file saltati da smart_retry (già processati)
                    skipped_by_smart_retry = sum(1 for r in result if r.get('skipped_by_smart_retry', False) and 
                                                r.get('validation_status') == 'Già processato (smart retry)')
                    
                    # Conta solo le validazioni effettive (escludendo i file non firmati e quelli saltati da smart retry)
                    # successful_validations = file processati con successo dal server (NON quelli saltati da smart retry)
                    # failed_validations = errori di comunicazione/processamento (NON file non firmati)
                    successful_validations = sum(1 for r in result if r.get('success', False) and 
                                                not (r.get('skipped_by_smart_retry', False) and 
                                                     r.get('validation_status') == 'Già processato (smart retry)'))
                    # Escludi i file non firmati dal conteggio degli errori
                    failed_validations = sum(1 for r in result if not r.get('success', False) and 
                                            r.get('error', '') != 'File non firmato digitalmente' and 
                                            r.get('validation_status') != 'File non firmato')
                    
                    # Conta le firme valide/non valide usando validation_status (escludendo i file saltati da smart retry e i file non firmati)
                    # I file saltati da smart retry hanno validation_status == 'Già processato (smart retry)'
                    # I file non firmati hanno validation_status == 'File non firmato'
                    valid_signatures = sum(1 for r in result if r.get('success', False) and 
                                          r.get('validation_status') == 'Firma valida')
                    invalid_signatures = sum(1 for r in result if r.get('success', False) and 
                                            r.get('validation_status') != 'Firma valida' and
                                            r.get('validation_status') != 'Già processato (smart retry)' and
                                            r.get('validation_status') != 'File non firmato')
                    
                    # Salva le statistiche per il messaggio finale
                    self._last_valid_signatures = valid_signatures
                    self._last_invalid_signatures = invalid_signatures
                    
                    # Conta i fallback (non più utilizzato - solo DSS)
                    fallback_count = 0
                    
                    # Mostra solo il riepilogo nella GUI (non duplicare i log del verificatore)
                    self.log_message(f"RISULTATI DETTAGLIATI:")
                    self.log_message(f"  File processati: {total_files}")
                    if skipped_by_smart_retry > 0:
                        self.log_message(f"  File saltati (smart retry - già processati): {skipped_by_smart_retry}")
                    if skipped_not_signed > 0:
                        self.log_message(f"  File scartati (non firmati digitalmente): {skipped_not_signed}")
                    self.log_message(f"  Validazioni richieste: {successful_validations}")
                    if failed_validations > 0:
                        self.log_message(f"  Validazioni fallite: {failed_validations}")
                    self.log_message(f"  Firma valida: {valid_signatures}")
                    if invalid_signatures > 0:
                        self.log_message(f"  Firma non valida: {invalid_signatures}")
                    if fallback_count > 0:
                        self.log_message(f"  File con fallback (data estratta non disponibile): {fallback_count}")
                        if self.show_fallback_warning:
                            self.log_message("  Suggerimento: Verifica i file con fallback per assicurarti che la validazione sia corretta.")
                    
                    # Mostra dettagli degli errori se presenti (deduplicati per file)
                    # Escludi i file non firmati dai dettagli errori (non sono errori di validazione)
                    if failed_validations > 0:
                        self.log_message(f"  Dettagli errori:")
                        seen_errors = {}  # Dizionario per deduplicare errori per file
                        for r in result:
                            if not r.get('success', False):
                                # Escludi i file non firmati dai dettagli errori
                                error_msg = r.get('error', 'Errore sconosciuto')
                                validation_status = r.get('validation_status', '')
                                if error_msg == 'File non firmato digitalmente' or validation_status == 'File non firmato':
                                    continue  # Salta i file non firmati - non sono errori di validazione
                                
                                # Gestisci sia 'file_path' che 'file' per compatibilità
                                file_path = r.get('file_path', r.get('file', ''))
                                if not file_path:
                                    continue
                                
                                try:
                                    file_path_obj = Path(file_path)
                                    file_name = file_path_obj.name
                                    # Usa il percorso assoluto come chiave per evitare duplicati
                                    abs_path = str(file_path_obj.resolve())
                                    if abs_path not in seen_errors:
                                        seen_errors[abs_path] = (file_name, error_msg)
                                except (ValueError, OSError):
                                    # Se non riesce a risolvere il path, usa solo il nome
                                    file_name = Path(file_path).name
                                    if file_name not in seen_errors:
                                        seen_errors[file_name] = (file_name, error_msg)
                        
                        for abs_path, (file_name, error_msg) in seen_errors.items():
                            self.log_message(f"    - {file_name}: {error_msg}")
                    
                    # Mostra dettagli sui file con firma non valida (escludendo i file saltati da smart retry)
                    if invalid_signatures > 0:
                        self.log_message(f"  Dettagli firme non valide:")
                        for r in result:
                            if (r.get('success', False) and 
                                r.get('validation_status') != 'Firma valida' and
                                not (r.get('skipped_by_smart_retry', False) and 
                                     r.get('validation_status') == 'Già processato (smart retry)')):
                                status = r.get('validation_status', 'Sconosciuto')
                                details = r.get('validation_details', '')
                                file_name = Path(r.get('file_path', '')).name
                                self.log_message(f"    - {file_name}: {status}")
                                if details:
                                    self.log_message(f"      {details}")
                    
                    # Mostra finestra di dialogo con messaggio di conclusione
                    self._show_validation_summary_dialog(
                        total_files, skipped_by_smart_retry, skipped_not_signed,
                        successful_validations, failed_validations,
                        valid_signatures, invalid_signatures, fallback_count
                    )
                else:
                    # Gestisce il caso Dict (modalità manuale)
                    # La struttura è: {'results': [...], 'summary': {'total_files': X, 'successful_verifications': Y, 'failed_verifications': Z}}
                    summary = result.get('summary', {})
                    total_files = summary.get('total_files', 0)
                    successful_files = summary.get('successful_verifications', 0)
                    failed_files = summary.get('failed_verifications', 0)
                    
                    self.log_message(f"RISULTATI MODALITÀ MANUALE:")
                    self.log_message(f"  File processati: {total_files}")
                    self.log_message(f"  File processati con successo: {successful_files}")
                    self.log_message(f"  File con errori: {failed_files}")
                    
                    # Mostra dettagli dei file processati
                    if 'results' in result and result['results']:
                        self.log_message(f"\nDETTAGLI FILE:")
                        for file_result in result['results']:
                            file_name = Path(file_result.get('file_path', '')).name
                            success = file_result.get('success', False)
                            status = file_result.get('validation_status', 'Sconosciuto')
                            details = file_result.get('validation_details', '')
                            
                            if success:
                                if status == 'Firma valida':
                                    self.log_message(f"  OK {file_name}: {status}")
                                else:
                                    self.log_message(f"  KO {file_name}: {status}")
                                    if details:
                                        self.log_message(f"      {details}")
                            else:
                                self.log_message(f"  ERRORE {file_name}: Errore nel processing")
                                if file_result.get('error'):
                                    self.log_message(f"      Errore: {file_result.get('error')}")
                    
                    # Mostra statistiche download
                    if 'download_stats' in result:
                        download_stats = result['download_stats']
                        self.log_message(f"\nSTATISTICHE DOWNLOAD:")
                        self.log_message(f"  Report scaricati: {download_stats.get('downloaded', 0)}")
                        self.log_message(f"  Download falliti: {download_stats.get('failed', 0)}")
                    
                    # Mostra statistiche di validazione
                    if 'validation_stats' in result:
                        validation_stats = result['validation_stats']
                        self.log_message(f"\nSTATISTICHE VALIDAZIONE:")
                        self.log_message(f"  Firma valida: {validation_stats.get('valid', 0)}")
                        self.log_message(f"  Firma non valida: {validation_stats.get('invalid', 0)}")
                        self.log_message(f"  Non determinabile: {validation_stats.get('unknown', 0)}")
                    
                    # Per il caso Dict, calcola le statistiche se disponibili
                    valid_signatures = 0
                    invalid_signatures = 0
                    if isinstance(result, dict) and 'results' in result:
                        valid_signatures = sum(1 for r in result['results'] if r.get('success', False) and r.get('validation_status') == 'Firma valida')
                        invalid_signatures = sum(1 for r in result['results'] if r.get('success', False) and 
                                                  r.get('validation_status') != 'Firma valida' and
                                                  r.get('validation_status') != 'File non firmato')
                    
                    # Controlla se è stato generato un file XLS e mostra messaggio con statistiche
                    self._check_and_show_xls_summary(download_path, valid_signatures, invalid_signatures)
                    
                    # Mostra finestra di dialogo con messaggio di conclusione (modalità manuale)
                    self._show_validation_summary_dialog(
                        total_files, 0, 0,
                        successful_files, failed_files,
                        valid_signatures, invalid_signatures, 0
                    )
            else:
                self.log_message("Validazione completata con errori")
                
        except Exception as e:
            self.log_message(f"Errore durante la validazione: {str(e)}")
            messagebox.showerror("Errore", f"Errore durante la validazione:\n{str(e)}")
        
        finally:
            # Ripristina l'interfaccia
            self.root.after(0, self.validation_completed)
    
    def _check_and_show_xls_summary(self, download_path: str, valid_signatures: int, invalid_signatures: int):
        """Controlla se è stato generato un file XLS e mostra un messaggio con le statistiche"""
        def check_xls_file():
            """Funzione helper per cercare il file XLS dopo un breve delay"""
            try:
                import time
                # Aspetta un po' per assicurarsi che il file XLS sia stato generato
                time.sleep(0.5)
                
                # Cerca file XLS nella directory di download
                download_dir = Path(download_path)
                if not download_dir.exists():
                    return
                
                # Cerca file .xlsx nella directory (ricerca ricorsiva)
                xls_files = list(download_dir.glob("*.xlsx"))
                
                # Se non trovato nella root, cerca anche nelle sottocartelle
                if not xls_files:
                    xls_files = list(download_dir.rglob("*.xlsx"))
                
                # Ordina per data di modifica (più recente prima)
                if xls_files:
                    xls_files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
                    latest_xls = xls_files[0]
                    
                    # Verifica che il file sia stato creato/modificato negli ultimi 5 minuti
                    # (per evitare di mostrare file vecchi)
                    file_mtime = latest_xls.stat().st_mtime
                    current_time = time.time()
                    if current_time - file_mtime < 300:  # 5 minuti
                        # Mostra messaggio con statistiche
                        message = f"Validazione completata!\n\n"
                        message += f"File XLS di sintesi generato:\n{latest_xls.name}\n\n"
                        message += f"Risultati:\n"
                        message += f"  • Firme valide: {valid_signatures}\n"
                        message += f"  • Firme non valide: {invalid_signatures}\n"
                        message += f"\nIl file è stato salvato in:\n{latest_xls.parent}"
                        
                        # Mostra il messaggio in modo thread-safe
                        self.root.after(0, lambda: messagebox.showinfo("Validazione completata", message))
            except Exception as e:
                # Ignora errori nel controllo XLS per non interrompere il flusso
                self.log_message(f"Nota: Impossibile verificare il file XLS generato: {e}")
        
        # Esegui il controllo in un thread separato per non bloccare
        threading.Thread(target=check_xls_file, daemon=True).start()
    
    def _show_validation_summary_dialog(self, total_files: int, skipped_by_smart_retry: int, 
                                        skipped_not_signed: int, successful_validations: int,
                                        failed_validations: int, valid_signatures: int,
                                        invalid_signatures: int, fallback_count: int):
        """Mostra una finestra di dialogo con il messaggio di conclusione della validazione"""
        def show_dialog():
            """Funzione helper per mostrare il dialogo in modo thread-safe"""
            try:
                message = "Validazione completata!\n\n"
                message += "RISULTATI DETTAGLIATI:\n"
                message += f"  File processati: {total_files}\n"
                
                if skipped_by_smart_retry > 0:
                    message += f"  File saltati (smart retry - già processati): {skipped_by_smart_retry}\n"
                if skipped_not_signed > 0:
                    message += f"  File scartati (non firmati digitalmente): {skipped_not_signed}\n"
                
                message += f"  Validazioni richieste: {successful_validations}\n"
                
                if failed_validations > 0:
                    message += f"  Validazioni fallite: {failed_validations}\n"
                
                message += f"  Firma valida: {valid_signatures}\n"
                
                if invalid_signatures > 0:
                    message += f"  Firma non valida: {invalid_signatures}\n"
                
                if fallback_count > 0:
                    message += f"  File con fallback (data estratta non disponibile): {fallback_count}\n"
                
                # Mostra il messaggio in modo thread-safe
                self.root.after(0, lambda: messagebox.showinfo("Validazione completata", message))
            except Exception as e:
                # Ignora errori per non interrompere il flusso
                self.log_message(f"Nota: Impossibile mostrare il dialogo di sintesi: {e}")
        
        # Esegui il dialogo in un thread separato per non bloccare
        threading.Thread(target=show_dialog, daemon=True).start()
    
    def validation_completed(self):
        """Chiamato quando la validazione è completata"""
        self.is_running = False
        self.start_button.config(state="normal")
        self.stop_button.config(state="disabled")
        self.progress.stop()
    
    def save_config(self):
        """Salva la configurazione in un file JSON"""
        # Calcola il valore della regex aggiornato se necessario
        folder_regex_value = self.folder_regex.get()
        # Se la regex salvata è quella vecchia (senza punto opzionale o con S finale), aggiorna
        if folder_regex_value == '.*\\.A_CL$' or folder_regex_value == '.*\\.A_CLS$':
            folder_regex_value = '.*\\.?A_CL$'
        
        config = {
            'input_dir': self.input_dir.get(),
            'download_dir': self.download_dir.get(),
            'verification_date': self.verification_date.get(),
            'validator_url': self.validator_url.get(),
            'naming_pattern': self.naming_pattern.get(),
            'validation_mode': self.validation_mode.get(),
            'download_reports': self.download_reports,
            'delay_seconds': self.delay_seconds.get(),
            'post_get_delay': self.post_get_delay.get(),
            'show_fallback_warning': self.show_fallback_warning,
            'file_handling': self.file_handling,
            'enable_folder_filter': self.enable_folder_filter.get(),
            'folder_regex': folder_regex_value,
            'dss_report_type': self.dss_report_type.get(),
            'dss_custom_url': self.dss_custom_url.get()
        }
        
        filename = filedialog.asksaveasfilename(
            title="Salva configurazione",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    json.dump(config, f, indent=2, ensure_ascii=False)
                self.log_message(f"Configurazione salvata in: {filename}")
            except Exception as e:
                messagebox.showerror("Errore", f"Errore nel salvare la configurazione:\n{str(e)}")
    
    def load_config(self):
        """Carica la configurazione da un file JSON"""
        filename = filedialog.askopenfilename(
            title="Carica configurazione",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        
        if filename:
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                
                # Applica la configurazione
                self.input_dir.set(config.get('input_dir', ''))
                self.download_dir.set(config.get('download_dir', ''))
                self.verification_date.set(config.get('verification_date', datetime.now().strftime("%Y-%m-%d")))
                self.validator_url.set(config.get('validator_url', 'https://vol.postecert.poste.it/verificatore/'))
                self.naming_pattern.set(config.get('naming_pattern', 'validita-firma-digitale_{date}_{filename}'))
                self.validation_mode.set(config.get('validation_mode', 'auto'))
                self.download_reports = config.get('download_reports', True)
                self.delay_seconds.set(config.get('delay_seconds', 2))
                self.post_get_delay.set(config.get('post_get_delay', 1.0))
                self.show_fallback_warning = config.get('show_fallback_warning', True)
                self.file_handling = config.get('file_handling', 'default')
                self.enable_folder_filter.set(config.get('enable_folder_filter', False))
                # Carica la regex, ma se è quella vecchia (senza punto opzionale o con S finale), aggiorna
                folder_regex_value = config.get('folder_regex', '.*\\.?A_CL$')
                if folder_regex_value == '.*\\.A_CL$' or folder_regex_value == '.*\\.A_CLS$':
                    folder_regex_value = '.*\\.?A_CL$'
                self.folder_regex.set(folder_regex_value)
                self.dss_report_type.set(config.get('dss_report_type', 'SIMPLE'))
                self.dss_custom_url.set(config.get('dss_custom_url', 'https://localhost:8443'))
                
                # Aggiorna lo stato del campo regex
                self._on_folder_filter_toggle()
                
                # Aggiorna i controlli in base al validatore selezionato
                self._on_validator_url_change()
                
                self.log_message(f"Configurazione caricata da: {filename}")
            except Exception as e:
                messagebox.showerror("Errore", f"Errore nel caricare la configurazione:\n{str(e)}")


def main():
    """Funzione principale"""
    root = tk.Tk()
    
    # Configura lo stile
    style = ttk.Style()
    style.theme_use('clam')
    
    # Crea l'applicazione
    app = DigitalSignatureValidatorGUI(root)
    
    # Avvia il loop principale
    root.mainloop()


if __name__ == "__main__":
    main()
