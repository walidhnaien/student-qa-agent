"""Agent student-qa sous forme de graphe LangGraph (analyse par Copilot CLI).

  extraire -> analyser -> valider -> verifier -> humain (PAUSE) -> creer
                 ^___________|          ^___________________________|
              JSON invalide               backlog ou config modifie
              (3 essais max)              depuis la verification

Installation :
  python -m pip install langgraph langgraph-checkpoint-sqlite

Commandes :
  python workflow/graph_agent.py lancer             Analyse, controle Jira (lecture seule), pause
  python workflow/graph_agent.py lancer --nouveau   Idem, en abandonnant l'execution en cours
  python workflow/graph_agent.py reprendre          Demande la cle du projet, puis cree dans Jira
  python workflow/graph_agent.py reprendre --confirme CLE   Idem sans question (Jenkins)
  python workflow/graph_agent.py etat               Affiche ou en est l'execution
  python workflow/graph_agent.py schema             Affiche le graphe au format Mermaid

Apres une erreur (Jira ou Copilot indisponible...), 'reprendre' repart de
l'etape en echec, sans refaire les etapes deja reussies.

Codes retour : 0 = OK (ou en pause), 1 = erreur, 2 = rien confirme.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from types import SimpleNamespace
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import run_agent as ra

MAX_ESSAIS = 3
BASE_ETAT = ra.OUT / "graph_etat.sqlite"
PROMPT_INITIAL = ra.PROMPT


class Etat(TypedDict, total=False):
    """Donnees partagees entre les noeuds, sauvegardees apres chaque etape."""
    modele: str      # modele Copilot, vide = modele par defaut
    essais: int      # nombre d'appels a Copilot
    reponse: str     # texte brut renvoye par Copilot
    erreur: str      # raison du rejet de la reponse, vide = valide
    empreinte: str   # empreinte du backlog et de la config verifies
    cle: str         # cle tapee par l'humain
    termine: bool    # True quand la creation Jira est finie


def empreinte():
    contenu = ra.BACKLOG.read_bytes() + (ra.ROOT / "config" / "project.yaml").read_bytes()
    return hashlib.sha256(contenu).hexdigest()


# ------------------------------------------------------------------ noeuds
def extraire(etat):
    print("[extraire] Lecture de la specification PDF", flush=True)
    ra.extract_spec(ra.load_config())
    return {"essais": 0, "erreur": ""}


def analyser(etat):
    essai = etat["essais"] + 1
    print(f"[analyser] Appel a Copilot CLI, essai {essai}/{MAX_ESSAIS}", flush=True)
    prompt = PROMPT_INITIAL
    if etat["erreur"]:
        # Le prompt reste sur une seule ligne et sans caractere special pour cmd.exe.
        raison = re.sub(r"[^\w .,:()/-]+", " ", etat["erreur"])[:300]
        prompt += f" Ta reponse precedente a ete rejetee : {raison}. Corrige ce point."
    ra.PROMPT = prompt  # lu par ra.call_agent
    return {"reponse": ra.call_agent(etat["modele"]), "essais": essai}


def valider(etat):
    try:
        data = ra.parse_backlog(etat["reponse"])
    except ra.WorkflowError as exc:
        print(f"[valider] Reponse rejetee : {exc}", flush=True)
        return {"erreur": str(exc)}
    ra.BACKLOG.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                          encoding="utf-8")
    ra.write_markdown(data)
    print(f"[valider] {len(data['stories'])} Stories valides", flush=True)
    return {"erreur": ""}


def verifier(etat):
    print("[verifier] Controle Jira (lecture seule)", flush=True)
    controle = empreinte()
    ra.prepare()
    return {"empreinte": controle}


def humain(etat):
    # interrupt() arrete le graphe ici ; il renvoie la cle tapee lors de la reprise.
    return {"cle": interrupt("Relire le backlog, puis confirmer avec la cle du projet")}


def creer(etat):
    if empreinte() != etat["empreinte"]:
        print("[creer] Backlog ou config modifie depuis la verification : "
              "rien n'est cree, nouvelle verification", flush=True)
        return {"empreinte": ""}
    print("[creer] Creation dans Jira", flush=True)
    code = ra.creer(SimpleNamespace(confirme=etat["cle"]))
    return {"termine": code == 0}


# ------------------------------------------------------------------- routes
def apres_valider(etat):
    if not etat["erreur"]:
        return "verifier"
    return "analyser" if etat["essais"] < MAX_ESSAIS else END


def apres_creer(etat):
    return END if etat["empreinte"] else "verifier"


def construire():
    graphe = StateGraph(Etat)
    for noeud in (extraire, analyser, valider, verifier, humain, creer):
        graphe.add_node(noeud.__name__, noeud)
    graphe.add_edge(START, "extraire")
    graphe.add_edge("extraire", "analyser")
    graphe.add_edge("analyser", "valider")
    graphe.add_conditional_edges("valider", apres_valider, ["verifier", "analyser", END])
    graphe.add_edge("verifier", "humain")
    graphe.add_edge("humain", "creer")
    graphe.add_conditional_edges("creer", apres_creer, ["verifier", END])
    return graphe


# ---------------------------------------------------------------- commandes
def executer(app, fil, entree):
    # durability="sync" : chaque etape est enregistree avant de passer a la suivante.
    app.invoke(entree, fil, durability="sync")
    return bilan(app, fil)


def bilan(app, fil):
    etat = app.get_state(fil)
    if etat.interrupts:
        print("\nEN PAUSE. Relisez output/stories/backlog.md (corrections dans "
              "backlog.json), puis lancez :\n  python workflow/graph_agent.py reprendre")
        return 0
    if etat.next:
        print(f"\nArrete a l'etape : {etat.next[0]}. Relancez avec 'reprendre'.")
        return 1
    if etat.values.get("erreur"):
        print(f"\nECHEC apres {etat.values['essais']} essais : {etat.values['erreur']}")
        return 1
    if not etat.values:
        print("Aucune execution. Commencez par 'lancer'.")
        return 1
    print("\nExecution terminee." if etat.values.get("termine")
          else "\nExecution terminee sans creation.")
    return 0 if etat.values.get("termine") else 2


def lancer(app, fil, cle, args):
    if app.get_state(fil).next and not args.nouveau:
        raise ra.WorkflowError(f"Une execution est deja en cours pour {cle}. "
                               "Utilisez 'reprendre' ou 'lancer --nouveau'.")
    app.checkpointer.delete_thread(cle)
    return executer(app, fil, {"modele": args.model or ""})


def reprendre(app, fil, cle, args):
    etat = app.get_state(fil)
    if not etat.next:
        return bilan(app, fil)
    if not etat.interrupts:
        print(f"Reprise a l'etape : {etat.next[0]}", flush=True)
        return executer(app, fil, None)
    reponse = args.confirme or input(f"Tapez {cle} pour confirmer la creation : ")
    if reponse.strip() != cle:
        print("Cle incorrecte : rien n'a ete cree, l'execution reste en pause.")
        return 2
    return executer(app, fil, Command(resume=cle))


def main():
    for flux in (sys.stdout, sys.stderr):
        flux.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="commande", required=True)
    p = sub.add_parser("lancer")
    p.add_argument("--model", help="modele Copilot a utiliser")
    p.add_argument("--nouveau", action="store_true",
                   help="abandonne l'execution en cours")
    p = sub.add_parser("reprendre")
    p.add_argument("--confirme", metavar="CLE", help="cle du projet Jira")
    sub.add_parser("etat")
    sub.add_parser("schema")
    args = parser.parse_args()

    if args.commande == "schema":
        print(construire().compile().get_graph().draw_mermaid())
        return 0
    try:
        cle = ra.load_config()["project"]["key"]
        fil = {"configurable": {"thread_id": cle}}  # une execution par projet Jira
        ra.OUT.mkdir(parents=True, exist_ok=True)
        with SqliteSaver.from_conn_string(str(BASE_ETAT)) as sauvegarde:
            app = construire().compile(checkpointer=sauvegarde)
            if args.commande == "lancer":
                return lancer(app, fil, cle, args)
            if args.commande == "reprendre":
                return reprendre(app, fil, cle, args)
            return bilan(app, fil)
    except (ra.WorkflowError, OSError, ValueError, KeyError,
            subprocess.TimeoutExpired) as exc:
        print(f"ERREUR : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
