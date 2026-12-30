# Backlog propose

## US-01 - Créer un étudiant

Exigence : EF-01

En tant qu'utilisateur, je souhaite créer un étudiant afin de l'ajouter à la liste.

```gherkin
Scénario : Création d'un étudiant avec des données valides
Étant donné que je suis sur la page de gestion des étudiants
Lorsque je renseigne tous les champs obligatoires avec des valeurs valides et que je soumets le formulaire
Alors l'étudiant est enregistré
Et il apparaît dans la liste des étudiants
```

A clarifier : TO_BE_CLARIFIED : quels champs sont obligatoires, quelles règles de validation s'appliquent (formats, longueurs et unicité de l'e-mail), et la classe est-elle une saisie libre ou une liste de valeurs ?

## US-02 - Valider les champs

Exigence : EF-02

En tant qu'utilisateur, je souhaite être averti des erreurs de saisie afin de corriger mes données avant l'enregistrement.

```gherkin
Scénario : Soumission avec un champ obligatoire vide
Étant donné que je suis sur le formulaire de création
Lorsque je laisse un champ obligatoire vide et que je soumets le formulaire
Alors un message d'erreur est affiché
Et aucun étudiant n'est créé
```

A clarifier : TO_BE_CLARIFIED : règles précises de validation des champs et texte ou langue des messages d'erreur.

## US-03 - Lister les étudiants

Exigence : EF-03

En tant qu'utilisateur, je souhaite consulter la liste des étudiants afin de connaître les étudiants enregistrés.

```gherkin
Scénario : Affichage de la liste
Étant donné que des étudiants existent dans le système
Lorsque j'ouvre la page de gestion des étudiants
Alors la liste affiche tous les étudiants enregistrés sous forme de tableau avec les colonnes ID, Prénom, Nom, Email, Classe et Action
Et le message « Chargement... » est affiché pendant la récupération des données
```

A clarifier : TO_BE_CLARIFIED : la liste doit-elle prévoir tri, recherche ou pagination ?

## US-04 - Actualiser la liste

Exigence : EF-04

En tant qu'utilisateur, je souhaite actualiser la liste afin de voir les données les plus récentes.

```gherkin
Scénario : Actualisation de la liste
Étant donné que la liste des étudiants est affichée
Lorsque je demande l'actualisation de la liste
Alors la liste est rechargée depuis le serveur
```

## US-05 - Supprimer un étudiant

Exigence : EF-05

En tant qu'utilisateur, je souhaite supprimer un étudiant afin de retirer une entrée devenue inutile ou erronée.

```gherkin
Scénario : Suppression d'un étudiant
Étant donné qu'un étudiant figure dans la liste
Lorsque je supprime cet étudiant
Alors il disparaît de la liste
Et il n'existe plus dans la base de données
```

A clarifier : TO_BE_CLARIFIED : une confirmation est-elle demandée avant la suppression ?

## US-06 - Conserver les données

Exigence : EF-06

En tant qu'utilisateur, je souhaite que mes données soient conservées afin de les retrouver après un redémarrage.

```gherkin
Scénario : Persistance après redémarrage
Étant donné qu'un étudiant a été créé
Lorsque les services sont arrêtés puis redémarrés sans suppression des volumes
Alors l'étudiant est toujours présent dans la liste
```

## Ambiguites

- Les champs visibles sont Prénom, Nom, Email et Classe : lesquels sont obligatoires, et la Classe est-elle une saisie libre ou une liste de valeurs ?
- Quelles sont les règles de validation précises (formats, longueurs, unicité de l'e-mail) ?
- La modification d'un étudiant est-elle prévue ?
- Une confirmation est-elle demandée avant la suppression ?
- Y a-t-il une authentification ou plusieurs rôles ?
- La liste doit-elle prévoir tri, recherche ou pagination ?
- Quelles sont les cibles de performance et de volumétrie attendues ?
- Quels messages d'erreur doivent être affichés (langue, texte) ?
- EF-07 (exposer une API REST pour les opérations sur les étudiants) n'est associé à aucune User Story dans la spécification. Les routes et méthodes HTTP sont présentées comme des hypothèses à confirmer.
