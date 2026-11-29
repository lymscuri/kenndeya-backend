# Décisions — apps/firstaid

Journal court des règles qui ne sont pas dans les protocoles eux-mêmes, pour le médecin relecteur.

## 2026-11-10 — Règle de routage du classifieur

Le classifieur (POST `/api/v1/firstaid/classify/`) ne rédige aucune consigne : il choisit un
identifiant de protocole publiable, ou `none`. Son prompt porte, pour chaque candidat, le titre
et la description du protocole, et la règle suivante :

> L'âge, la grossesse, la cause (chute, malaise, accident) ou le lieu ne changent pas le scénario ;
> seul compte l'état de la personne. Si la personne est inconsciente, ne réagit pas ou ne se
> réveille pas et que sa respiration n'est pas décrite, choisir `unconscious_breathing` : son
> parcours vérifie ensuite la respiration. Si la personne est consciente, ou si la situation est
> autre (saignement, étouffement, douleur, malaise sans perte de connaissance…) et qu'aucun
> scénario de la liste ne la décrit, répondre `none`.

La phrase citant `unconscious_breathing` n'est émise que si ce protocole fait partie des
candidats publiables du moment ; le reste de la règle reste vrai quand d'autres protocoles seront
ajoutés. Motivation : le texte « ma femme est enceinte et elle ne se réveille pas » était classé
`none` au lieu de `unconscious_breathing`.

## 2026-11-10 — Entrée « saignement abondant » dans la règle de routage

Même mécanique conditionnelle que pour `unconscious_breathing` : si `severe_bleeding` fait partie
des candidats publiables, le prompt ajoute :

> Si la personne saigne abondamment ou sans arrêt (le sang coule ou gicle, « beaucoup de sang »),
> choisir `severe_bleeding`, quelle que soit la cause ou la partie du corps.

et retire « saignement » des exemples de situations menant à `none`. Quand `severe_bleeding` n'est
pas publiable, la règle reste celle du 2026-11-10 ci-dessus, « saignement » compris dans les
exemples de `none`.

## 2026-11-29 — Numéros d'urgence par pays (442 conservé provisoirement)

Un référentiel par pays (`apps/firstaid/emergency.py`) remplace la lecture directe de
`settings.EMERGENCY_NUMBER` dans les endpoints. Les réponses de `protocols/:id/`, `meta/` et
`classify/` portent désormais `emergency_contacts` (numéro, nature, libellé localisé, `verified`,
`source`), `country` et `country_resolved`, en plus d'`emergency_number` inchangé. Le paramètre
`country` (GET) ou le champ `country` (POST) est optionnel : absent ou inconnu → GN.

**Guinée (GN)** : le numéro `442` servi depuis le début est une valeur historique Kendeya ; aucune
source officielle ne l'a confirmée à ce jour. Il reste le `primary` servi par défaut pour ne pas
changer le comportement de l'application mobile pendant les tests. Les numéros officiels
identifiés sont `18` (Protection civile / Sapeurs-pompiers), `117` (Police) et `115` (ligne santé
ANSS) ; ils sont exposés dans `emergency_contacts` avec `verified: true`, `442` avec
`verified: false`. La variable d'environnement `EMERGENCY_NUMBER`, si elle est définie, remplace
toujours le `primary` de GN (compatibilité) ; le défaut du code reste `442`.

**Éthiopie (ET)** : `907` (ambulance), `939` (pompiers), `991` (police), tous `verified: false`,
ajoutés pour les essais du DG à Addis-Abeba.

**Décision à prendre AVANT toute mise en production publique** : confirmer auprès de l'ARPT et de
la Protection civile le numéro principal à afficher en Guinée (`442` ou `18`), puis mettre à jour
le référentiel et passer le contact retenu en `verified: true`. Tant que ce point n'est pas tranché,
`442` est servi avec la mention `verified: false` dans `emergency_contacts`.

Règle de validation des protocoles (`schema.py`) : les numéros `18`, `907`, `939`, `991` sont
ajoutés aux numéros interdits en dur, mais seulement en tant que numéro isolé (« le 18 »,
« call 18 », « appelez 18 ») ; « 18 ans », « 18 months », « 18-second » restent autorisés. Le seul
moyen d'afficher le numéro dans un texte reste le placeholder `{emergency_number}`, résolu avec le
`primary` du pays demandé.
