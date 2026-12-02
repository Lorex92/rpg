# Fucina LoRA

Programmino per allenare LoRA di stile su Illustrious e WAI SDXL, pensato per una RTX 3060 da 12 GB su Windows 10. Sotto c'e kohya sd-scripts v0.9.1, sopra un'interfaccia nel browser con quattro passi.

## Installazione (una volta sola)

Serve Python 3.10 a 64 bit dal sito ufficiale (python-3.10.11-amd64.exe), con il py launcher che l'installer mette di default. Poi doppio clic su `installa.bat` e si aspetta: scarica sd-scripts, PyTorch con CUDA 12.1 e il resto, una decina di GB fra tutto. La cartella mettila in un percorso corto e senza spazi, tipo `C:\FucinaLoRA`.

## Uso

Doppio clic su `avvia.bat`, si apre il browser su http://127.0.0.1:7861.

1. Crei un progetto, il nome diventa anche il nome del file LoRA.
2. Nel tab Immagini incolli il percorso della cartella o trascini i file. Doppioni tolti, immagini enormi ridotte a 2048, trasparenze su bianco.
3. Nel tab Tag premi Tagga tutto: la prima volta scarica il tagger WD v3 (gira su CPU, la GPU resta libera). I tag che descrivono lo stile vengono tolti di proposito, cosi lo stile finisce nel LoRA e non in "watercolor (medium)". Clicchi le immagini per correggere i tag, e con la modifica di massa aggiungi o togli un tag da tutte.
4. Nel tab Allena indichi il modello base, la trigger word, il profilo, e premi Avvia. Ogni N epoche salva un LoRA e genera le anteprime, cosi scegli quello giusto invece dell'ultimo, che spesso e gia cotto.

Il training gira con priorita bassa, quindi il PC resta usabile. Il comando completo finisce in `progetti\<nome>\comando.txt`, se vuoi ritoccarlo a mano.

## Profili

Leggero allena a 768 px: meno VRAM, meno calore, meno dettaglio fine. Bilanciato a 1024 px e rank 16 e il punto di partenza. Qualita usa rank 32 e accumulo del gradiente, va bene quando lo stile ha tanto dettaglio di texture.

Tutti allenano solo la UNet con AdamW8bit a 1e-4, cosine, min SNR 5, noise offset 0.03, latenti e testi in cache, gradient checkpointing e SDPA.
