# Maquettes

Les maquettes HTML du produit, gardées dans le dépôt pour qu'aucune ne se perde dans un fil de discussion. Chacune s'ouvre par un double-clic dans un navigateur : aucun serveur, aucune installation.

## En attente de décision

### Module « Entretien de sites » (`site-care-module/`)

Nouveau module, dans son propre dépôt comme la réceptionniste et le Wallet : contrôler de l'extérieur les sites d'entreprises qui en ont déjà un, écrire quand un point mérite une correction, vendre la correction à prix fixe et le suivi mensuel.

| Fichier | Ce qu'il montre | État |
|---|---|---|
| Canevas de design https://claude.ai/artifact/9Tu1aW28Ky1HobHybj3G15 (sources et note : `site-care-module/maquette-v3-telephone/`) | **La V2 du module, sur téléphone** (07/12, troisième passe) : une seule appli cliquable, treize écrans, aucune phrase d'explication. Accueil d'un coup d'œil (sites piratés, sites pas à jour, contactés), « À contacter » avec le sélecteur de l'iPhone et un chiffre qui suit le filtre, la fiche avec la preuve d'abord, dix mails à relire à la suite, « Contactés », l'assistant avec ses conversations rangées par jour comme dans Claude ou ChatGPT. Plus d'onglets « Sans email » ni « À revoir », plus de Veille ni de « Clients en suivi » dans la barre du bas. Chiffres de la prod du 7 décembre, noms inventés | **Validée le 07/12, codée le jour même** (module v1.15.0) ; les quatre points tranchés avec les choix de la maquette, ce qui a bougé en codant est dans la note |
| Canevas de design https://claude.ai/artifact/Y6Dsa2yaw7x3qS7oyQ1VWX (sources : `site-care-module/maquette-v2/`) | **Version 2, cliquable** (11/11) : sept écrans reliés. Une seule liste « Mes prospects » propre au module (plus de page « Contrôles »), des phrases à la place des pastilles, l'email d'abord, la recherche du module avec les métiers à cocher librement, la page pour le prospect refaite comme une lettre et devenue facultative | Codée et en ligne depuis le 11/11 au soir |
| `site-care-module/entretien-de-sites-captures.html` (+ `captures/`) | **Première version, refusée le 11/11** (« j'aurais plutôt vu une maquette Claude Code et pas simplement des screens » ; doublon Mes prospects / Contrôles, pastilles illisibles, page du prospect « pas compréhensible »). Vingt-quatre captures du vrai logiciel : le module dans le sélecteur, la page « Contrôles » (douze points par site), l'atelier d'un contrôle (Points, Offre, Message avec ou sans lien, Activité, Plus), le bilan vu par le prospect, « Contrôler des sites », la veille, les suivis, les réglages ; iPad portrait, sombre, ordinateur, téléphone. Résultats réels de 150 sites contrôlés le 11/11, noms changés | **Refusée le 11/11**, remplacée par la version 2 |
| `site-care-module/NOTE.md` | Le pourquoi, ce que Léo a tranché, d'où viennent les données, ce qui est inventé, les points à trancher, comment rejouer | À jour |

### Présence humaine sur la démo (`human-presence/`)

Ticket Asana « [IA Code] Présence humaine sur la démo ». Trois briques pour franchir le mur clic → contact de la vague 3 (environ 95 visites humaines, un seul message laissé).

| Fichier | Ce qu'il montre | État |
|---|---|---|
| `human-presence/banner-card.html` | La carte « Qui est derrière ce site » dans le bandeau démo : variantes C, A, B ; pastille, bureau, mobile ; site clair ou sombre | **Codée et en ligne le 03/10** (variante C, bouton « Me répondre », prix et date de retrait) |
| `human-presence/banner-receptionist.html`, rangée avec le module réceptionniste ([son dépôt](https://github.com/DevLeadHunter/devleadhunter-module-receptionist/tree/main/docs/mockups/human-presence), même chemin) | La réceptionniste Léa dans le bandeau : onglet dans la carte (position 1) ou panneau séparé (position 2) | En attente |
| `human-presence/email-frank.html` | L'email franc en HTML : référence, variante (a) texte + signature, variante (b) avec une carte « Votre site, déjà en ligne » ; signature réelle ou allégée | En attente |
| `human-presence/email-frank-finalistes.html` (+ `email-vignette-exemple.jpg`, `email-capture-exemple.jpg`) | **Tranchée le 04/10 et codée** : proposition 1 sans titre ni image, réglage « Habillage » par modèle |
| `human-presence/email-frank-declinaisons.html` | Cinq déclinaisons du mail franc dans le gabarit de dibodev.fr, compatibles avec les modèles actuels (habillage, encadré du site, récapitulatif, photo du commerce, en-tête personnel) ; ordinateur et téléphone | En attente |
| `human-presence/email-frank-dibodev.html` | Variante (b) refaite le 03/10 au soir : le mail franc dans la mise en page de l'accusé de réception de dibodev.fr (carte blanche, bouton violet, trois étapes, signature) | En attente |
| `human-presence/NOTE.md` | Le pourquoi, les huit choix à trancher, l'avis donné sur chacun, l'effort et le plan d'implémentation | À jour |

### Trouver des prospects (`prospect-search/`)

| Fichier | Ce qu'il montre | État |
|---|---|---|
| `prospect-search/recherche-v5-captures.html` (+ `captures-v5/`) | **Douze vraies captures du logiciel** : la page « Nouvelle recherche » en quatre étapes, le volet « Recherche en cours » gardé d'une page à l'autre, la notification d'un nouveau lead, l'onglet « À valider » de Mes prospects, la fiche d'un lead, le thème sombre et le téléphone | **Retenue le 05/10** et intégrée au pixel près ; en attente de mise en ligne |
| `prospect-search/vivier-v4.html` | **Les leads en direct, version reprise** (maquette qui vit) : page des leads avec critères vérifiés en pastilles, barre de répartition, tri en lot ; page « Nouvelle recherche » en cinq questions avec résumé et coût ; barre de suivi large et basse sur les autres pages ; trois noms de menu à comparer | **Refusée le 04/10** ; décisions prises ensuite (voir la note) : la suite se construit dans le logiciel |
| `prospect-search/vivier-v3.html` | Première version du vivier en direct | Direction retenue le 04/10, remplacée par la v4 |
| `prospect-search/recherche-v2.html` | Première proposition : la phrase, le parcours, le fil | **Refusée le 04/10** (« aucune ne me plaît ») |
| `prospect-search/NOTE.md` | Ce qui est demandé, ce que montre le vivier, d'où vient chaque élément (dibodev.fr, PrePeers B2B, web), ce que cela change, les points à trancher | À jour |

### Page d'un site démo (`demo-site-page/`)

| Fichier | Ce qu'il montre | État |
|---|---|---|
| `demo-site-page/site-demo-atelier-captures.html` (+ `captures-atelier/`) | **L'atelier** : le site en plein écran dans un vrai téléphone ou un vrai écran d'ordinateur, barre d'outils en bas (Template, Couleurs, Photos, Prestations, Vidéo, Plus), volet qui monte sans jamais cacher le site ; captures du vrai logiciel sur iPad portrait, sombre, ordinateur | **Retenue le 06/10, codée et en prod le 07/10** (atelier + grille de photos au doigt sur tactile, liste à la souris) ; voir la note pour ce qui reste à vérifier sur un vrai iPad |
| `demo-site-page/captures-v1/` | L'état d'aujourd'hui (Résumé, Configuration, téléphone) et deux captures de la première proposition en onglets | **v1 refusée le 06/10** (« ça ressemble à ce que j'ai déjà ») |
| `demo-site-page/NOTE.md` | Le pourquoi, les trois directions, ce que l'atelier garde de l'existant, le code touché sur la branche `mockup/demo-site-page`, les points à trancher | À jour |

### Page d'une réceptionniste (`receptionist-page/`), rangée avec le module réceptionniste

Le dossier vit dans [le dépôt du module](https://github.com/DevLeadHunter/devleadhunter-module-receptionist/tree/main/docs/mockups/receptionist-page) (même chemin, index dans son `docs/mockups/README.md`) :

| Fichier | Ce qu'il montre | État |
|---|---|---|
| `receptionist-page/receptionniste-atelier-captures.html` (+ `captures-atelier/`) | **Le même atelier pour la réceptionniste** : la page de démo en plein écran dans un vrai téléphone, six outils en bas ; Identité en volet (la page change en direct pendant qu'on tape), Réponses, Demandes, Alertes, Vidéo et Plus en pages dédiées ; captures du vrai logiciel sur les deux vraies réceptionnistes, iPad portrait, sombre, ordinateur | **Retenue le 07/10, codée et en prod le jour même** (`da2f1e3d`, livrée par l'autre session) ; règle : pas de volet quand l'aperçu n'est pas utile ; voir la note pour ce qui reste à vérifier sur un vrai iPad |
| `receptionist-page/captures-aujourdhui/` | L'état d'aujourd'hui sur iPad : la page d'une réceptionniste vendue déborde à droite, le reste est une longue colonne de cartes | Constat |
| `receptionist-page/NOTE.md` | Le pourquoi, le constat, ce que l'atelier contient, le code touché, les points à trancher | À jour |
| `receptionist-page/PROMPT-IMPLEMENTATION.md` | Le prompt à coller à un modèle de code pour implémenter l'atelier de la réceptionniste à partir de la branche de maquette | À jour |

### Nouvelle template électricien (`electrician-template/`)

| Fichier | Ce qu'il montre | État |
|---|---|---|
| `electrician-template/electricien-v5.html` (+ dossier `electricien-v5-photos/`) | Cinquième version : fond blanc, bleu nuit et touches ambre, haut de page en deux colonnes sans texte sur la photo ; trois états, dont un vrai prospect avec ses propres photos ; réglage « sections du CMS » | **Retenue et codée le 05/10** : template `electrician-eclat` |
| `electrician-template/electricien-v4.html` | Quatrième version : texte sur une grande photo, cartes de couleurs | **Refusée le 05/10** |
| `electrician-template/electricien-halo.html` (+ quatre captures pleine page) | Troisième version : sobre, portée par les photos, calée sur les champs réels du contenu | « Pas mal » mais loin de l'effet attendu (05/10) |
| `electrician-template/electricien-clarte.html` (+ deux captures pleine page) | Deuxième version, dans l'esprit de dibodev.fr | « Beaucoup mieux » mais encore loin des meilleures templates (05/10) |
| `electrician-template/electricien-lueur.html` | Première version : page sombre qui s'allume, interrupteur, disjoncteurs | **Refusée le 05/10** |
| `electrician-template/NOTE.md` | Le pourquoi, la correspondance avec les sections du CMS, ce qui est inventé, les points à trancher | À jour |

### Ailleurs

- **Espace client de la réceptionniste** : la refonte du 01/10 (tableau de bord clair, quatre chiffres sur 30 jours, graphique) a été envoyée en captures, retour attendu avant de styliser les écrans secondaires. Maquettes publiées : v6 https://claude.ai/artifact/MPU1yQjGhRAUpDPFj6wizR et v7 https://claude.ai/artifact/6XhTx9kxyx7r7t1xiuhqPX.
- **Module Apple Wallet** : `design/wallet/` sur la branche `feat/apple-wallet-module` (page d'inscription client, chevalet, surface commerçant).

## Tranchées et codées

| Fichier | Ce qu'il montre | Devenu |
|---|---|---|
| `campaign-results-tab.html` | L'onglet « Résultats » d'une campagne (maquette v4) | Codé et en prod le 03/10 |
| `module-assistant/` (canevas https://claude.ai/artifact/8qtVr3pvwG4h1Xk3Q1Jmky, note dans `NOTE.md`) | La page « Assistant » des modules Missions et Entretien de sites : suggestions à toucher, réponses en cartes, graphique ou réponse reçue, bouton orange au centre de la barre du bas | Codée le 16/11 ; restes listés dans la note (réponse écrite depuis le chat, nom des départements) |
| `electrician-template/electricien-v5.html` | La nouvelle template électricien (cinquième version) | Template `electrician-eclat` (dépôt `devleadhunter-template-electrician-eclat`), codée le 05/10 |
