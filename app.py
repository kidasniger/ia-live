import io
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import wave

# En mode fenêtre (Windows), il n'y a pas de console
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
VOIX = os.path.join(BASE, "voix", "fr_FR-tom-medium.onnx")

if "--test" in sys.argv:
    try:
        import llama_cpp
        from piper_tts import PiperVoice
        son = io.BytesIO()
        with wave.open(son, "wb") as w:
            PiperVoice.load(VOIX).synthesize_wav("Bonjour.", w)
        assert len(son.getvalue()) > 1000, "voix muette"
    except Exception as e:
        print(e)
        sys.exit(1)
    print("OK")
    sys.exit(0)

import tkinter as tk
from tkinter import filedialog
from tkinter.scrolledtext import ScrolledText

from llama_cpp import Llama
from piper_tts import PiperVoice, SynthesisConfig

DOSSIER = os.path.join(os.path.expanduser("~"), ".ia-live")
MEMOIRE = os.path.join(DOSSIER, "cerveau.txt")
SYSTEME = "Tu es un assistant vocal. Réponds toujours en français, en une ou deux phrases courtes."

file_ui = queue.Queue()
historique = []
llm = None
file_voix = queue.Queue()


def jouer(chemin):
    if sys.platform == "win32":
        import winsound
        winsound.PlaySound(chemin, winsound.SND_FILENAME)
    else:
        # aplay doit utiliser les bibliothèques du système, pas celles du paquet
        env = dict(os.environ)
        env.pop("LD_LIBRARY_PATH", None)
        if "LD_LIBRARY_PATH_ORIG" in env:
            env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
        subprocess.run(["aplay", "-q", chemin], env=env, check=True)


def parler():
    voix = None
    chemin = os.path.join(tempfile.gettempdir(), f"ia-live-{os.getpid()}.wav")
    while True:
        phrase = file_voix.get()
        try:
            voix = voix or PiperVoice.load(VOIX)
            with wave.open(chemin, "wb") as w:
                voix.synthesize_wav(phrase, w, syn_config=SynthesisConfig(length_scale=0.9))
            jouer(chemin)
        except Exception as e:
            statut(f"Erreur voix : {e}")


def dire(phrase):
    phrase = re.sub(r"[*#`_]", "", phrase).strip()
    if re.search(r"\w", phrase):
        file_voix.put(phrase)


def statut(texte):
    file_ui.put(("statut", texte))


def charger(chemin):
    global llm
    try:
        statut("Chargement du cerveau...")
        llm = Llama(model_path=chemin, n_ctx=2048,
                    n_threads=max(1, (os.cpu_count() or 2) // 2), verbose=False)
        os.makedirs(DOSSIER, exist_ok=True)
        with open(MEMOIRE, "w", encoding="utf-8") as f:
            f.write(chemin)
        historique.clear()
        file_ui.put(("pret", ""))
    except Exception as e:
        file_ui.put(("echec", f"Erreur : {e}"))


def lancer(chemin):
    bouton.config(state="disabled")
    importer.config(state="disabled")
    threading.Thread(target=charger, args=(chemin,), daemon=True).start()


def choisir():
    chemin = filedialog.askopenfilename(title="Choisir le cerveau (.gguf)",
                                        filetypes=[("Modèle GGUF", "*.gguf")])
    if chemin:
        lancer(chemin)
    elif llm is None:
        etat.config(text="Aucun cerveau : clique sur Importer le cerveau")


def demarrer():
    try:
        with open(MEMOIRE, encoding="utf-8") as f:
            chemin = f.read().strip()
    except OSError:
        chemin = ""
    if os.path.isfile(chemin):
        lancer(chemin)
    else:
        choisir()


def repondre(question):
    historique.append({"role": "user", "content": question})
    # certains modèles refusent le rôle "system" : la consigne va dans le premier message
    recents = historique[-7:]
    premier = {"role": "user", "content": SYSTEME + "\n\n" + recents[0]["content"]}
    messages = [premier] + recents[1:]
    reponse = ""
    nombre, debut = 0, None
    tampon = ""
    try:
        for morceau in llm.create_chat_completion(messages, max_tokens=200, stream=True):
            texte = morceau["choices"][0]["delta"].get("content", "")
            reponse += texte
            if texte:
                debut = debut or time.time()
                nombre += 1
            file_ui.put(("texte", texte))
            # chaque phrase terminée est lue sans attendre la fin de la réponse
            *phrases, tampon = re.split(r"(?<=[.?…\u0021])\s+", tampon + texte)
            for phrase in phrases:
                dire(phrase)
        dire(tampon)
        historique.append({"role": "assistant", "content": reponse})
        duree = time.time() - debut if debut else 0
        vitesse = f"{(nombre - 1) / duree:.1f} mots/s" if duree > 0 else ""
        file_ui.put(("pret", "\n\n"))
        if vitesse:
            statut(f"Prêt ({vitesse})")
    except Exception as e:
        historique.pop()
        file_ui.put(("pret", f"\nErreur : {e}\n\n"))


def ecrire(texte):
    zone.config(state="normal")
    zone.insert("end", texte)
    zone.config(state="disabled")
    zone.see("end")


def envoyer(event=None):
    question = saisie.get().strip()
    if not question or str(bouton["state"]) == "disabled":
        return
    saisie.delete(0, "end")
    bouton.config(state="disabled")
    importer.config(state="disabled")
    etat.config(text="Réflexion...")
    ecrire(f"Toi : {question}\nIA : ")
    threading.Thread(target=repondre, args=(question,), daemon=True).start()


def actualiser():
    while not file_ui.empty():
        genre, valeur = file_ui.get()
        if genre == "statut":
            etat.config(text=valeur)
        elif genre == "texte":
            ecrire(valeur)
        elif genre == "pret":
            ecrire(valeur)
            etat.config(text="Prêt")
            bouton.config(state="normal")
            importer.config(state="normal")
        elif genre == "echec":
            etat.config(text=valeur)
            importer.config(state="normal")
            if llm is not None:
                bouton.config(state="normal")
    root.after(50, actualiser)


root = tk.Tk()
root.title("IA Live")
root.geometry("600x450")
etat = tk.Label(root, text="Démarrage...", anchor="w")
etat.pack(fill="x", padx=8, pady=4)
importer = tk.Button(root, text="Importer le cerveau", command=choisir)
importer.pack(anchor="e", padx=8)
bas = tk.Frame(root)
bas.pack(side="bottom", fill="x", padx=8, pady=8)
saisie = tk.Entry(bas)
saisie.pack(side="left", fill="x", expand=True)
saisie.bind("<Return>", envoyer)
bouton = tk.Button(bas, text="Envoyer", command=envoyer, state="disabled")
bouton.pack(side="right", padx=(8, 0))
zone = ScrolledText(root, wrap="word", state="disabled")
zone.pack(fill="both", expand=True, padx=8)

threading.Thread(target=parler, daemon=True).start()
root.after(200, demarrer)
actualiser()
root.mainloop()
