# Entretien de sites : la V2 sur téléphone (maquette du 7 décembre 2026)

Canevas cliquable : https://claude.ai/artifact/9Tu1aW28Ky1HobHybj3G15
Sources : ce dossier (`Main.dc.html` = toute l'appli, les autres fichiers = la même appli ouverte à un autre écran, `canvas.json` = la disposition).

## Pourquoi

Léo, le 7 décembre : il n'utilise plus que ce module, seulement sur son iPhone (PWA), surtout pour les sites piratés et un peu pour les sites pas à jour, et seulement par e-mail. Il passe beaucoup par l'assistant. Sa demande : « Avant de coder, je te laisse me faire une maquette de tout ça pour me présenter une vraie V2 fonctionnelle. » Il autorise à repartir de zéro.

## Ce qu'il a relevé, et la cause trouvée dans le code

| Ce qu'il voit | La cause | Dans la V2 |
|---|---|---|
| « OpenStreetMap ne répond pas » | La recherche de la nuit abandonne à la première erreur du service de cartes (HTTP 502 le 6 décembre à 22 h 31 UTC, 0 site lu), et sa note technique s'affiche telle quelle sur « Mes prospects » pendant 24 h (`index.vue`, `lastSearchNote` ; `open_map.py` ligne 264) | La recherche réessaie toute seule dans la nuit. Si elle échoue quand même, l'accueil le dit en une phrase, sans nom de service : écran « Accueil : une nuit sans recherche » |
| Le filtre n'est pas un sélecteur de l'iPhone | `UiSelectField` du cœur est une liste déroulante dessinée | Un vrai `<select>` : l'iPhone ouvre sa roulette |
| « Site piraté » choisi, le chiffre reste à 1 900 | `site_service.py` : les chiffres des onglets (`tab_counts`) ne tiennent pas compte du filtre de type | Plus d'onglets. Le chiffre est dans le sélecteur et dans la phrase, et il suit le filtre |
| « À revoir », il ne le fera jamais | 194 sites : 151 illisibles, 25 qui ne répondent plus, le reste hors sujet | Sortis de l'écran. Le logiciel les relit seul chaque semaine |
| Pas d'adresse e-mail : ne pas afficher | 1 379 sites, dont 30 piratés | Sortis de l'écran. L'adresse est recherchée à chaque relecture ; trouvée, le site arrive dans « À contacter » |
| Pas de vue d'un coup d'œil ; la page Veille peu utile | Cinq onglets et une page Veille à trois colonnes pensée pour l'ordinateur | Un accueil : sites piratés, sites pas à jour, contactés, les trois derniers de chaque. La Veille disparaît ; sa seule date utile (PHP 8.2 le 31 décembre) tient en une ligne de l'accueil |
| « Clients en suivi » : aucun | 0 client en suivi en prod | Retirée de la barre du bas. Elle revient d'elle-même au premier client |
| Les photos de preuve sont refaites plusieurs fois | Un jeu de photos par notification et un autre par fiche, chacun avec ses règles de reprise (`case_screenshots_service.py`, `notification_detail_service.py`) | Un seul jeu par site, pris à la découverte, montré partout |
| Mails écrits par l'assistant : la page du prospect doit montrer la preuve | La page publique ne reçoit la photo que si la fiche ou la notification a déjà été ouverte, ce qui n'arrive pas quand tout passe par l'assistant | Aucun mail ne part sans la photo sur la page. Chaque mail relu l'affiche (« Cette photo est déjà sur sa page ») |
| Pas d'historique dans l'assistant | La conversation ne vit que dans la mémoire de la page (`ModuleAssistantChat.vue`) | Conversations gardées côté serveur : reprises sur l'accueil de l'assistant, page « Conversations » par jour, avec ce que chacune a donné. Le module Missions en profite aussi |

## Ce que montre la maquette

Barre du bas : **Accueil · À contacter · Assistant (bouton orange) · Contactés · Notifications**. Aujourd'hui : Mes prospects · Veille · Assistant · Clients en suivi · Notifications.

- **Accueil** : la phrase de la nuit, puis trois blocs (Sites piratés, Sites pas à jour, Contactés) avec leur chiffre et leurs trois derniers. Un bouton : « Écrire aux 10 plus récents ».
- **À contacter** : le sélecteur de l'iPhone avec les chiffres, « Écrire aux 10 premiers », puis les sites par jour de découverte, deux lignes chacun (ce qui a été vu, puis l'entreprise et sa ville). Tout en bas, une ligne discrète vers les sites mis de côté.
- **La fiche** : la preuve d'abord, puis le prix, l'adresse, le site. Le bouton « Écrire le mail » reste collé en bas. Puis le mail, « Programmer pour demain à 9 h » ou « Envoyer maintenant ».
- **Dix mails à la suite** : un mail à la fois, sous le nom de l'entreprise et la mention « La photo de la preuve est sur sa page ». « Valider », « Pas comme ça » (une remarque, il est réécrit), « Ne pas écrire à ce site ». Puis un seul envoi pour tous.

**Deuxième passe du 7 décembre** (Léo : « l'état actuel, niveau UX, est impeccable ? aéré, épuré, pas trop d'informations d'un coup ? ») : non, six défauts corrigés. Une seule forme de liste partout (lignes de deux lignes dans un bloc, sans chevron) ; dans « À contacter », plus de prix, d'étiquette ni de « Aussi : … » par site, plus de phrase de comptage ; sur la fiche, plus de phrase d'explication ni de cadres gris ; dans les mails à la suite, la preuve réduite à une mention ; dans « Contactés », la ligne ne répète plus le titre de son groupe ; dans l'assistant, un seul accès à l'historique. Ce qui a quitté la liste (prix, autres soucis, technologie en étiquette) reste sur la fiche.
- **Contactés** : programmés, ont ouvert le lien, reçu, adresse en erreur. Une fiche avec le fil des événements et le mail parti ; « Écrire une relance ».
- **Assistant** : suggestions, reprises, historique. « Écris à 10 sites piratés » mène aux dix mails à relire, puis revient dans la conversation.

## D'où viennent les chiffres

Lus en prod le 7 décembre, en lecture seule : 5 332 sites ; 2 958 à contacter, dont 48 piratés et 2 426 pas à jour (version à risque ou mise à jour en retard, hors piratés) ; 24 mails partis depuis le 29 novembre (18 reçus, 4 liens ouverts, 2 adresses en erreur, aucune réponse) ; 1 379 sans adresse e-mail dont 30 piratés ; 194 à revoir ; 777 sans souci ; 0 client en suivi.

**Inventé** : les noms, les villes, les adresses (le dépôt est public : aucun vrai site n'est associé à ses défauts), la phrase « 1 264 sites lus cette nuit, 2 piratés, 31 pas à jour » (la vraie nuit du 6 décembre n'a rien lu), les heures d'ouverture des liens, les conversations de l'historique, le texte des mails.

## À trancher par Léo

1. **La ligne « 2 350 sites mis de côté »** en bas de « À contacter » : la garder (elle dit où sont passés les sites) ou ne rien montrer du tout.
2. **La relance** depuis « Contactés » : la proposer, ou rester à un seul mail par prospect.
3. **Les 30 sites piratés sans adresse e-mail** : les laisser de côté, ou chercher plus loin (page de contact, mentions légales, fiche Google).
4. **Programmer à 9 h par défaut**, avec « Envoyer maintenant » en second : ou l'inverse.
5. **L'historique de l'assistant** : tout garder, ou effacer les conversations de plus de trois mois.

## Vérifié, et ce qui ne l'est pas

- Chaque écran rendu hors canevas à 390 × 844, en clair et en sombre (`tools/render_board.js` du dossier `devleadhunter-module-site-care-mockup`, puis une capture Playwright) : aucun débordement.
- Les parcours joués par script : accueil → dix mails → programmés → contactés ; filtre qui change le chiffre ; une fiche → mail → envoi ; assistant → dix mails → retour dans la conversation → historique ; relance.
- **Pas vérifié** : les clics dans le canevas publié lui-même (la page demande le compte de Léo ; l'extension Chrome n'était pas connectée ce jour-là).

## Si Léo valide : l'ordre du code

1. API du module : chiffres qui suivent le filtre, listes « à contacter » sans les sites sans adresse ni à revoir, date de découverte, recherche de la nuit qui réessaie.
2. Cœur : un jeu de photos par site, pris à la découverte ; la page du prospect l'exige avant tout envoi.
3. Cœur : conversations de l'assistant gardées côté serveur.
4. Écrans du module : accueil, « À contacter », fiche, mails à la suite, « Contactés » ; barre du bas.
