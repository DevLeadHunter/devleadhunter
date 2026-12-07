# Entretien de sites : la V2 sur téléphone (maquette du 7 décembre 2026)

Canevas cliquable : https://claude.ai/artifact/9Tu1aW28Ky1HobHybj3G15
Sources : ce dossier (`Main.dc.html` = toute l'appli, les autres fichiers = la même appli ouverte à un autre écran, `canvas.json` = la disposition).

## Pourquoi

Léo, le 7 décembre : il n'utilise plus que ce module, seulement sur son iPhone (PWA), surtout pour les sites piratés et un peu pour les sites pas à jour, et seulement par e-mail. Il passe beaucoup par l'assistant. Sa demande : « Avant de coder, je te laisse me faire une maquette de tout ça pour me présenter une vraie V2 fonctionnelle. » Il autorise à repartir de zéro.

## Ce qu'il a relevé, et la cause trouvée dans le code

| Ce qu'il voit | La cause | Dans la V2 |
|---|---|---|
| « OpenStreetMap ne répond pas » | La recherche de la nuit abandonne à la première erreur du service de cartes (HTTP 502 le 6 décembre à 22 h 31 UTC, 0 site lu), et sa note technique s'affiche telle quelle sur « Mes prospects » pendant 24 h (`index.vue`, `lastSearchNote` ; `open_map.py` ligne 264) | La recherche réessaie toute seule dans la nuit. Si elle échoue quand même, une ligne sous le titre de l'accueil, sans nom de service : « Pas de recherche cette nuit, reprise ce soir » |
| Le filtre n'est pas un sélecteur de l'iPhone | `UiSelectField` du cœur est une liste déroulante dessinée | Un vrai `<select>` : l'iPhone ouvre sa roulette |
| « Site piraté » choisi, le chiffre reste à 1 900 | `site_service.py` : les chiffres des onglets (`tab_counts`) ne tiennent pas compte du filtre de type | Plus d'onglets. Le chiffre est dans le sélecteur, et il suit le filtre |
| « À revoir », il ne le fera jamais | 194 sites : 151 illisibles, 25 qui ne répondent plus, le reste hors sujet | Sortis de l'écran. Le logiciel les relit seul chaque semaine |
| Pas d'adresse e-mail : ne pas afficher | 1 379 sites, dont 30 piratés | Sortis de l'écran. L'adresse est recherchée à chaque relecture ; trouvée, le site arrive dans « À contacter » |
| Pas de vue d'un coup d'œil ; la page Veille peu utile | Cinq onglets et une page Veille à trois colonnes pensée pour l'ordinateur | Un accueil : sites piratés, sites pas à jour, contactés, avec le chiffre, ce qui est nouveau depuis la nuit et les trois derniers de chacun. La Veille disparaît |
| « Clients en suivi » : aucun | 0 client en suivi en prod | Retirée de la barre du bas. Elle revient d'elle-même au premier client |
| Les photos de preuve sont refaites plusieurs fois | Un jeu de photos par notification et un autre par fiche, chacun avec ses règles de reprise (`case_screenshots_service.py`, `notification_detail_service.py`) | Un seul jeu par site, pris à la découverte, montré partout, avec sa date |
| Mails écrits par l'assistant : la page du prospect doit montrer la preuve | La page publique ne reçoit la photo que si la fiche ou la notification a déjà été ouverte, ce qui n'arrive pas quand tout passe par l'assistant | Aucun mail ne part sans la photo sur la page. C'est une règle du logiciel : rien ne le répète à l'écran |
| Pas d'historique dans l'assistant | La conversation ne vit que dans la mémoire de la page (`ModuleAssistantChat.vue`) | Conversations gardées côté serveur. Une page « Conversations » comme dans Claude ou ChatGPT : un titre par ligne, rangés par jour, la conversation ouverte surlignée, « Nouvelle », une recherche. Le module Missions en profite aussi |

## Ce que montre la maquette (état après la troisième passe)

Barre du bas : **Accueil · À contacter · Assistant (bouton orange) · Contactés · Notifications**. Aujourd'hui : Mes prospects · Veille · Assistant · Clients en suivi · Notifications.

Une seule forme de liste dans toute l'appli : le nom de l'entreprise en gras, un fait dessous, dans un bloc. Aucune phrase n'explique le fonctionnement.

- **Accueil** : trois blocs (Sites piratés, Sites pas à jour, Contactés). Chacun : son chiffre, une pastille (« +2 cette nuit », « 4 ont ouvert le lien ») et ses trois derniers. Un seul bouton : « Écrire aux 10 plus récents ».
- **À contacter** : le sélecteur de l'iPhone avec les chiffres, « Écrire aux 10 plus récents », puis les sites par jour de découverte. La loupe ouvre la recherche.
- **La fiche** : le nom, ce qui a été vu, la photo de la preuve et sa date, puis quatre lignes sans étiquette (ce qu'on propose et son prix, l'adresse, le site, les autres soucis). « Écrire le mail » reste collé en bas. Puis le mail, « Programmer pour demain à 9 h » ou « Envoyer maintenant ».
- **Dix mails à la suite** : un mail à la fois sous le nom de l'entreprise, « 3 / 10 ». « Valider », « Pas comme ça » (une remarque, il est réécrit), « Ne pas écrire à ce site ». Puis un seul envoi pour tous.
- **Contactés** : programmés, ont ouvert le lien, pas encore ouvert, adresse en erreur. Une fiche avec le fil (reçu, lien ouvert, pas encore de réponse) et le mail parti ; « Écrire une relance ».
- **Assistant** : le bouton orange ouvre une conversation vide, quatre suggestions au-dessus du champ. En haut à gauche « Conversations » ; dans une conversation, « Nouvelle » à droite.

## Les trois passes du 7 décembre

**Deuxième passe** (Léo : « l'état actuel, niveau UX, est impeccable ? aéré, épuré, pas trop d'informations d'un coup ? ») : non, six défauts corrigés (une seule forme de liste, plus de prix ni d'étiquette par ligne, plus de phrase d'explication sur la fiche, la preuve réduite à une mention dans les mails à la suite, plus de répétition du titre de groupe, un seul accès à l'historique).

**Troisième passe** (Léo, mêmes mots, avec le skill `ui-ux-pro-max` et une maquette de référence « aussi clean, même si c'est pas la même DA ») :

- Ses reproches : dans l'assistant, « reprendre, tout voir, en carte, je trouve ça nul » ; « le bouton +, le bouton historique, c'est nul niveau UX » ; « la liste des conversations, on comprend même pas que c'est une liste de conversations », s'inspirer de Claude et de ChatGPT ; « je comprends pas le site mis de côté avec le numéro, la carte » ; « si on met un texte pour expliquer une fonctionnalité, c'est que la fonctionnalité n'est pas assez bien pensée ». Gardé à sa demande : le rangement par date.
- Ce qui a changé : l'assistant refait (conversation vide avec suggestions, page « Conversations » en titres d'une ligne rangés par jour, boutons avec leur mot) ; l'écran « Sites mis de côté » et sa ligne supprimés ; toutes les phrases d'explication retirées (phrase de la nuit, « la photo est sur sa page », textes après l'envoi, phrase de « Contactés », légendes) ; le sélecteur de « Contactés » retiré (la page est déjà rangée par état) ; la ligne « PHP 8.2 s'arrête le 31 décembre » retirée de l'accueil ; les icônes de couleur retirées des listes ; sur la fiche, les étiquettes (« Son adresse, trouvée sur son site ») remplacées par les valeurs seules.
- Repris de la référence : un titre de page à 24 px, un libellé discret au-dessus d'un grand chiffre et d'une pastille, des lignes séparées par un filet dans un bloc, 20 px de marge et des lignes d'au moins 68 px, des libellés de section en petites capitales.
- Règles du skill appliquées : zones de toucher d'au moins 44 px espacées de 8 px, texte courant à 16 px, contraste d'au moins 4,5, une seule famille d'icônes, un seul bouton principal par écran, contour visible au clavier, mouvement coupé si l'iPhone le demande, clair et sombre contrôlés tous les deux.

## D'où viennent les chiffres

Lus en prod le 7 décembre, en lecture seule : 5 332 sites ; 2 958 à contacter, dont 48 piratés et 2 426 pas à jour (version à risque ou mise à jour en retard, hors piratés) ; 24 mails partis depuis le 29 novembre (18 reçus, 4 liens ouverts, 2 adresses en erreur, aucune réponse) ; 1 379 sans adresse e-mail dont 30 piratés ; 194 à revoir ; 777 sans souci ; 0 client en suivi.

**Inventé** : les noms, les villes, les adresses (le dépôt est public : aucun vrai site n'est associé à ses défauts), « +2 cette nuit » et « +31 cette nuit » (la vraie nuit du 6 décembre n'a rien lu), les heures d'ouverture des liens, les conversations de l'historique, le texte des mails.

## À trancher par Léo

1. **La relance** depuis « Contactés » : la proposer, ou rester à un seul mail par prospect.
2. **Les 30 sites piratés sans adresse e-mail** : les laisser hors de l'écran, ou chercher plus loin (page de contact, mentions légales, fiche Google).
3. **Programmer à 9 h par défaut**, avec « Envoyer maintenant » en second : ou l'inverse.
4. **L'historique de l'assistant** : tout garder, ou effacer les conversations de plus de trois mois.

Tranché le 7 décembre : pas d'écran ni de ligne « sites mis de côté ».

## Vérifié, et ce qui ne l'est pas

- 23 états de l'appli rendus hors canevas à 390 × 844, en clair et en sombre (`tools/render_board.js` du dossier `devleadhunter-module-site-care-mockup`, puis une capture Playwright), tous regardés : aucun débordement.
- 58 contrôles joués par script : accueil → dix mails → programmés → contactés ; filtre qui change le chiffre ; une fiche → mail → envoi ; assistant → dix mails → retour dans la conversation → liste des conversations (celle qu'on quitte est gardée, celle qu'on rouvre est surlignée, « Nouvelle », recherche) ; relance ; plus aucune des phrases d'explication retirées.
- **Pas vérifié** : les clics dans le canevas publié lui-même (la page demande le compte de Léo ; l'extension Chrome n'était pas connectée ce jour-là, aux trois passes).

## Codée le 7 décembre (module v1.15.0)

Maquette validée, les décisions laissées au développement, avec une consigne : corriger au passage ce qui
n'allait pas entre les pages qui font la même chose (notifications, fiches, assistant).

Les quatre points, tranchés avec les choix de la maquette :

1. **Une relance**, une seule, proposée depuis la fiche d'un site contacté ; elle répond au premier mail.
2. **Les sites piratés sans adresse** restent hors de l'écran ; l'adresse est recherchée à chaque relecture.
3. **« Programmer pour demain à 9 h » d'abord**, « Envoyer maintenant » ensuite, partout : fiche, mails à la
   suite, volet d'une notification.
4. **L'historique de l'assistant garde tout.**

Ce qui a bougé en codant :

- La suggestion « Écris à 10 sites piratés » dit le nombre qui reste (« Écris aux 3 sites piratés ») et
  disparaît quand il n'en reste aucun : elle ne promet plus dix mails pour répondre « aucun site ».
- La recherche des conversations lit les questions, les réponses et les sites cités, pas seulement le titre.
- Le retour arrière rend la place laissée dans toutes les pages du dashboard ; une conversation s'ouvre sur sa
  dernière question, et la fin d'une série de mails lancée par l'assistant ramène à la conversation.
- La Veille n'est plus dans le menu, mais l'assistant y mène quand on lui en parle ; une date qui concerne
  plusieurs sites ouvre « À contacter » sur son type de souci.
- Reste en l'état : le mail écrit depuis une notification est gardé sur la notification, celui de la fiche sur
  le site. Deux brouillons pour un même site, sans conséquence tant qu'un seul part (l'autre est refusé).

## L'ordre du code (prévu le 7 décembre, suivi)

1. API du module : chiffres qui suivent le filtre, listes « à contacter » sans les sites sans adresse ni à revoir, date de découverte, recherche de la nuit qui réessaie.
2. Cœur : un jeu de photos par site, pris à la découverte ; la page du prospect l'exige avant tout envoi.
3. Cœur : conversations de l'assistant gardées côté serveur.
4. Écrans du module : accueil, « À contacter », fiche, mails à la suite, « Contactés » ; barre du bas.
