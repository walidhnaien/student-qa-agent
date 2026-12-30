"""Lance l'agent student-qa sans IDE.

  python workflow/run_agent.py analyser   Spec PDF -> output/stories/backlog.json + backlog.md
                                          (IA, aucun acces a Jira)
  python workflow/run_agent.py verifier   Teste Jira et affiche ce qui serait cree (lecture seule)
  python workflow/run_agent.py creer      Cree Stories et sous-taches, apres avoir tape la cle du projet
  python workflow/run_agent.py creer --confirme CLE   Idem sans question (Jenkins, apres validation)

Codes retour : 0 = OK, 1 = erreur, 2 = annule.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "stories"
SPEC_TXT = OUT / "spec.txt"
BACKLOG = OUT / "backlog.json"
FIELDS = ("story_id", "requirement_id", "summary", "description",
          "acceptance_criteria")

# Une seule ligne : un retour a la ligne serait coupe par copilot.cmd sous Windows.
PROMPT = (
    "Phase 1 uniquement. Lis config/project.yaml puis output/stories/spec.txt, "
    "qui contient le texte extrait de la specification PDF. Applique la skill "
    "requirement-analysis. Reponds UNIQUEMENT par un objet JSON valide, sans "
    "commentaire, avec deux cles : stories (liste d'objets ayant les cles "
    "story_id, requirement_id, summary, description, acceptance_criteria, "
    "clarifications, toutes en texte) et ambiguities (liste de textes). "
    "summary contient le titre sans l'identifiant US-XX. N'invente rien."
)


class WorkflowError(Exception):
    pass


def load_config():
    with open(ROOT / "config" / "project.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------- analyser
def extract_spec(config):
    from pypdf import PdfReader

    pdf = ROOT / config["requirements"]["source"]
    if not pdf.exists():
        raise WorkflowError(f"Specification introuvable : {pdf}")
    text = "\n".join(p.extract_text() or "" for p in PdfReader(pdf).pages)
    if len(text.strip()) < 200:
        raise WorkflowError("PDF sans texte exploitable (document scanne ?)")
    OUT.mkdir(parents=True, exist_ok=True)
    SPEC_TXT.write_text(text, encoding="utf-8")


def call_agent(model):
    exe = shutil.which("copilot")
    if not exe:
        raise WorkflowError("Commande 'copilot' introuvable : installez Copilot CLI")
    cmd = [exe, "-p", PROMPT, "--agent", "student-qa", "-s", "--no-ask-user",
           "--disable-builtin-mcps"]
    for tool in ("shell", "write", "url", "read(.env)",
                 "student-qa-jira", "student-qa-jenkins"):
        cmd += ["--deny-tool", tool]
    if model:
        cmd += ["--model", model]
    run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                         encoding="utf-8", errors="replace",
                         stdin=subprocess.DEVNULL, timeout=1800)
    if run.returncode != 0:
        raise WorkflowError(f"Copilot a echoue ({run.returncode}) :\n"
                            f"{run.stderr or run.stdout}")
    return run.stdout


def parse_backlog(text):
    start, end = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "reponse_brute.txt").write_text(text, encoding="utf-8")
        raise WorkflowError("Reponse non JSON, voir output/stories/reponse_brute.txt")
    return validate(data)


def validate(data):
    stories = data.get("stories") if isinstance(data, dict) else None
    if not isinstance(stories, list) or not stories:
        raise WorkflowError("Backlog sans Story")
    seen = set()
    for s in stories:
        if not isinstance(s, dict):
            raise WorkflowError("Story mal formee dans le backlog")
        sid = s.get("story_id")
        for field in FIELDS:
            if not isinstance(s.get(field), str) or not s[field].strip():
                raise WorkflowError(f"{sid} : champ '{field}' manquant ou non texte")
        if not re.fullmatch(r"US-\d+", sid) or sid in seen:
            raise WorkflowError(f"Identifiant invalide ou en double : {sid}")
        seen.add(sid)
        # create_jira_story ajoute deja le prefixe "US-XX - "
        s["summary"] = re.sub(rf"^{sid}\s*[-–:]\s*", "", s["summary"].strip())
        clar = s.get("clarifications") or ""
        s["clarifications"] = ("\n".join(map(str, clar))
                               if isinstance(clar, list) else str(clar))
    return data


def write_markdown(data):
    lines = ["# Backlog propose", ""]
    for s in data["stories"]:
        lines += [f"## {s['story_id']} - {s['summary']}", "",
                  f"Exigence : {s['requirement_id']}", "", s["description"], "",
                  "```gherkin", s["acceptance_criteria"], "```", ""]
        if s["clarifications"]:
            lines += [f"A clarifier : {s['clarifications']}", ""]
    if data.get("ambiguities"):
        lines += ["## Ambiguites", ""] + [f"- {a}" for a in data["ambiguities"]]
    (OUT / "backlog.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def analyser(args):
    extract_spec(load_config())
    print("Analyse par l'agent en cours...", flush=True)
    data = parse_backlog(call_agent(args.model))
    BACKLOG.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    write_markdown(data)
    print(f"{len(data['stories'])} Stories proposees. A relire : "
          "output/stories/backlog.md (corrections dans backlog.json)")
    return 0


# ---------------------------------------------------------- verifier / creer
def prepare():
    if not BACKLOG.exists():
        raise WorkflowError("Pas de backlog.json : lancez d'abord 'analyser'")
    data = validate(json.loads(BACKLOG.read_text(encoding="utf-8")))
    config = load_config()
    key = config["project"]["key"]

    sys.path.insert(0, str(ROOT))
    from MCP import jira_server as jira

    result = jira.test_jira_connection()
    if not result.startswith("JIRA_CONNECTION_SUCCESS"):
        raise WorkflowError(result)
    types = jira.get_project_issue_types(key)
    if not types.startswith("ISSUE_TYPES_FOUND"):
        raise WorkflowError(
            f"{types}\nSi le projet {key} n'existe pas encore, creez-le avec : "
            "python scripts/jira/create_project.py")

    options = config.get("jira", {})
    subtasks = config.get("subtasks", []) if options.get("create_subtasks") else []
    if not options.get("create_stories"):
        raise WorkflowError("jira.create_stories vaut false dans project.yaml")
    if "| Name: Story |" not in types:
        raise WorkflowError(f"Type 'Story' absent du projet {key} :\n{types}")
    if subtasks and "| Subtask: True" not in types:
        raise WorkflowError(f"Aucun type sous-tache dans {key} :\n{types}")

    print(f"Projet Jira : {key}")
    for s in data["stories"]:
        print(f"  {s['story_id']} - {s['summary']}  (+{len(subtasks)} sous-taches)")
    n = len(data["stories"])
    print(f"Maximum a creer : {n} Stories, {n * len(subtasks)} sous-taches "
          "(les doublons seront ignores)", flush=True)
    return jira, key, data["stories"], subtasks


def check(result, accepted):
    print(result.replace("\n", " | "), flush=True)
    if result.split("\n", 1)[0] not in accepted:
        raise WorkflowError("Arret au premier echec")
    return re.search(r"^Jira Key: (\S+)", result, re.M).group(1)


def verifier(args):
    prepare()
    return 0


def creer(args):
    jira, key, stories, subtasks = prepare()
    answer = args.confirme or input(f"Tapez {key} pour confirmer la creation : ")
    if answer.strip() != key:
        print("Annule, rien n'a ete cree.")
        return 2
    for s in stories:
        parent = check(
            jira.create_jira_story(key, s["story_id"],
                                   s["requirement_id"], s["summary"],
                                   s["description"], s["acceptance_criteria"],
                                   s["clarifications"], confirmed=True),
            ("STORY_CREATED", "STORY_ALREADY_EXISTS"))
        for name in subtasks:
            check(jira.create_jira_subtask(key, parent, name, confirmed=True),
                  ("SUBTASK_CREATED", "SUBTASK_ALREADY_EXISTS"))
    print("Termine.")
    return 0


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="commande", required=True)
    p = sub.add_parser("analyser")
    p.add_argument("--model", help="modele Copilot a utiliser")
    p.set_defaults(func=analyser)
    sub.add_parser("verifier").set_defaults(func=verifier)
    p = sub.add_parser("creer")
    p.add_argument("--confirme", metavar="CLE", help="cle du projet Jira")
    p.set_defaults(func=creer)
    args = parser.parse_args()
    try:
        return args.func(args)
    except (WorkflowError, OSError, ValueError, KeyError,
            subprocess.TimeoutExpired) as exc:
        print(f"ERREUR : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
