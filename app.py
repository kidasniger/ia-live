import os
import queue
import sys
import threading
import urllib.request

# En mode fenêtre (Windows), il n'y a pas de console
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

if "--test" in sys.argv:
    try:
        import llama_cpp
    except Exception as e:
        print(e)
        sys.exit(1)
    print("OK")
    sys.exit(0)

import tkinter as tk
from tkinter.scrolledtext import ScrolledText

from llama_cpp import Llama

FICHIER = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
URL = "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/" + FICHIER
DOSSIER = os.path.join(os.path.expanduser("~"), ".ia-live")
MODELE = os.path.join(DOSSIER, FICHIER)
SYSTEME = "Tu es un assistant vocal. Réponds toujours en français, en une ou deux phrases courtes."

file_ui = queue.Queue()
historique = []
llm = None


def statut(texte):
    file_ui.put(("statut", texte))


def charger():
    global llm
    try:
        if not os.path.exists(MODELE):
            os.makedirs(DOSSIER, exist_ok=True)

            def progres(blocs, taille_bloc, total):
                if total > 0:
                    pct = min(100, blocs * taille_bloc * 100 // total)
                    statut(f"Téléchargement du cerveau : {pct} %")

            urllib.request.urlretrieve(URL, MODELE + ".part", progres)
            os.replace(MODELE + ".part", MODELE)
        statut("Chargement du cerveau...")
        llm = Llama(model_path=MODELE, n_ctx=2048,
                    n_threads=max(1, (os.cpu_count() or 2) // 2), verbose=False)
        file_ui.put(("pret", ""))
    except Exception as e:
        statut(f"Erreur : {e}")


def repondre(question):
    historique.append({"role": "user", "content": question})
    messages = [{"role": "system", "content": SYSTEME}] + historique[-7:]
    reponse = ""
    try:
        for morceau in llm.create_chat_completion(messages, max_tokens=200, stream=True):
            texte = morceau["choices"][0]["delta"].get("content", "")
            reponse += texte
            file_ui.put(("texte", texte))
        historique.append({"role": "assistant", "content": reponse})
        file_ui.put(("pret", "\n\n"))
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
    root.after(50, actualiser)


root = tk.Tk()
root.title("IA Live")
root.geometry("600x450")
etat = tk.Label(root, text="Démarrage...", anchor="w")
etat.pack(fill="x", padx=8, pady=4)
bas = tk.Frame(root)
bas.pack(side="bottom", fill="x", padx=8, pady=8)
saisie = tk.Entry(bas)
saisie.pack(side="left", fill="x", expand=True)
saisie.bind("<Return>", envoyer)
bouton = tk.Button(bas, text="Envoyer", command=envoyer, state="disabled")
bouton.pack(side="right", padx=(8, 0))
zone = ScrolledText(root, wrap="word", state="disabled")
zone.pack(fill="both", expand=True, padx=8)

threading.Thread(target=charger, daemon=True).start()
actualiser()
root.mainloop()
