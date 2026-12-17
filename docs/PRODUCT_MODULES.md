# Modules produit — architecture

> Source de vérité de la séparation entre le cœur DevLeadHunter (module **Sites web**) et les modules produit
> optionnels, chacun dans son dépôt de l'organisation GitHub `DevLeadHunter`.

| Module | Clé (stockée en base) | Dépôt | Par défaut |
| --- | --- | --- | --- |
| Sites web (le cœur) | `websites` | `DevLeadHunter/devleadhunter` | toujours actif |
| Réceptionniste IA | `ai-assistant` | `DevLeadHunter/devleadhunter-module-receptionist` | activé |
| Cartes Apple Wallet | `apple-wallet` | `DevLeadHunter/devleadhunter-module-apple-wallet` | désactivé |
| Entretien de sites | `site-care` | `DevLeadHunter/devleadhunter-module-site-care` | désactivé |

La clé `ai-assistant` est historique (déjà écrite dans `prospects.contacted_by_module`, `presenter_videos.module`) :
elle ne change pas.

## Installé ≠ activé

- **Installé** : le dépôt du module est récupéré au déploiement, à la version épinglée dans
  [`product-modules.json`](../product-modules.json). L'API installe le paquet Python `api/` du module, `web/` et
  `demo-host/` étendent ses layers Nuxt.
- **Activé** : interrupteur du super admin, page **Paramètres → Administration → Modules**
  (`/dashboard/admin/modules`), stocké dans la table `product_modules` (`module_key`, `is_enabled`).
  Module coupé : ses routes API répondent 404, ses tâches de fond s'arrêtent (≤ 30 s), il disparaît du sélecteur de
  module, et la file d'envoi saute tout message qui utilise une de ses variables (raison « Module « X » désactivé »).
  Les webhooks Stripe du module restent traités (la facturation suit Stripe quoi qu'il arrive).

Le cœur ne doit **jamais** importer un module : il le découvre et l'appelle par le contrat. Un module qui plante au
chargement est écarté (raison visible sur la page Modules) et le cœur tourne sans lui.

## API — le contrat

- `api/core/product_modules/contract.py` : `ProductModule` (clé, libellé, routers, tâches de fond, migrations, seed,
  bibliothèque d'emails, webhooks Stripe, balises des pages démo, slugs, stockage, sidecar desktop…).
- `api/core/product_modules/campaign_offer.py` : `CampaignOffer`, ce qu'un module vend par les campagnes
  (variables email/SMS, gardes, valeurs, modèles SMS).
- `api/core/product_modules/notification_detail.py` : ce qu'un module dit d'une de ses notifications pour sa page
  (`notification_detail` : les cas, leurs faits, leurs preuves, le site à photographier ; `notification_email_request` :
  le brief du mail d'un cas ; `send_notification_email` : l'envoi par le module). Le cœur photographie les sites
  (PageSpeed Insights, `services/site_screenshot_service.py`) et écrit le mail avec Claude
  (`services/prospect_email_writer.py`, `NOTIFICATION_EMAIL_MODEL`) ; le module envoie, avec ses propres règles.
  Un cas qui porte un `problem_view` est aussi photographié sur la page que le module construit pour montrer son
  problème (`notification_problem_page`, par exemple les liens cachés d'un site piraté, montrés dans un cadre) : le
  cœur la dépose dans le bucket le temps de la photo, puis l'efface. Le module peut aussi rendre la page du site avec
  le problème en haut, son élément marqué `data-problem-frame` (`notification_site_page`) : « Sur ordinateur » et
  « Sur téléphone » sont alors pris sur cette page, coupés autour du cadre rouge que le cœur dessine
  (`services/problem_frame.py`), et une vue où le cadre n'apparaît pas reprend le site tel qu'il est. Un cas n'a
  qu'un jeu de photos, gardé dans
  `module_case_screenshots` (dossier `images/cases/{module}/{utilisateur}`, `services/case_screenshots_service.py`) :
  ses notifications et la page du module (la fiche d'un site, `case_screenshots_service.page_screenshots`) montrent ce
  même jeu, avec le moment de la prise (`taken_at`). Il est pris quand le cas est signalé ou ouvert pour la première
  fois, repris seulement quand le site ou son problème change (le `label` du `problem_view` n'est plus celui de la
  photo gardée) ou que `CAPTURE_VERSION` monte (la photo d'un problème inchangé est alors gardée telle quelle), effacé
  après 90 jours sans ouverture ; les notifications d'avant cette
  règle gardent les photos prises pour elles. Un module retrouve la photo du problème avec
  `notification_detail_service.latest_problem_photograph` (la page envoyée au prospect ; avec `problem_view`, seule
  une photo de ce problème-là est rendue), ou la fait prendre sur-le-champ avec
  `case_screenshots_service.problem_photograph_now` avant d'envoyer un mail qui promet cette preuve. Une photo reprise
  efface les fichiers de la précédente : un module qui garde une photo avec ce qu'il a envoyé en fait sa copie
  (`r2_storage.copy_public_object` vers `r2_storage.kept_screenshots_folder`, jamais purgé). Le mail écrit
  pour un cas est gardé sur la notification (`notifications.email_drafts`) jusqu'à son envoi ; Claude l'écrit en tâche
  de fond, qu'un volet fermé n'arrête pas. Le module reçoit l'heure d'écriture de chaque mail gardé
  (`StoredNotification.emails_written_at`). Un mail programmé pour plus tard passe par les envois programmés du cœur
  (`scheduled_emails`, `kind = notification_email`), qui le confient au module à l'heure dite.
- Mails écrits depuis les pages d'un module : le module les programme avec
  `scheduled_email_service.schedule_module_email` (`kind = module_email`, `module_key`, `case_key` = l'enregistrement
  du module) ; à l'heure dite, le cœur appelle le crochet `send_scheduled_email` du module, qui envoie avec ses
  propres règles ou refuse par `ModuleEmailRefusal` (l'envoi passe en échec avec sa raison).
  `pending_module_email` dit si un mail attend encore son heure, `send_time_label` écrit l'heure en mots
  (« lundi 30 novembre à 9 h »). Un flux `text/event-stream` se fabrique avec `core/server_sent_events.py`.
- Assistant d'un module (`services/module_assistant_engine.py`) : un outil rend ses premières lignes (`rows`, des
  `AssistantRow` : `title`, `fact`, `to`, la page qu'ouvre la ligne), `rest_label` (« et 7 autres ») et `action`
  (`AssistantAction` : `label`, `to`), le bouton qui continue sur une page du module (« Écrire les mails de ces 4
  sites ») ; la réponse prend ceux du dernier outil qui a rendu des lignes, et le chat du cœur les dessine de la même
  façon pour tous les modules. Un outil peut aussi rendre `email_review` (`AssistantEmailReview` : `label`,
  `record_ids`), des mails que la page fait écrire et relire un par un avant tout envoi ; la réponse porte alors
  `email_review` à la place des cartes. `AssistantArgumentReader.whole_numbers` lit une liste d'identifiants donnée
  par le modèle.
- `api/core/product_modules/registry.py` : découverte par entry point `devleadhunter.product_modules`.
- `api/services/product_module_service.py` : interrupteurs ; `api/services/campaign_offers.py` : les offres vues par
  le moteur de campagnes ; `api/services/product_module_loop_supervisor.py` : tâches de fond.

Un module déclare, dans le `pyproject.toml` de son dossier `api/` :

```toml
[project.entry-points."devleadhunter.product_modules"]
ai-assistant = "devleadhunter_receptionist.module:ReceptionistModule"
```

Son code importe le cœur par ses noms habituels (`from models.prospect_db import ProspectDB`, `from core.database
import Base`…) : il tourne toujours avec la racine `api/` du cœur dans le `sys.path`.

### Routes HTTP du cœur liées aux modules

- `GET /api/v1/product-modules` (tout utilisateur connecté) →
  `[{ "key": "ai-assistant", "label": "Réceptionniste IA", "has_email_templates": true, "has_sms_templates": true }]`
  : les modules installés **et** activés (le module Sites web n'y figure pas, il est toujours là).
  `has_email_templates` : l'offre du module apporte des variables qu'un modèle d'email peut utiliser ;
  `has_sms_templates` : elle ajoute au moins un modèle à la bibliothèque de SMS. Un module qui écrit ses messages
  lui-même (Entretien de sites, Missions) renvoie `false` aux deux.
- `GET /api/v1/admin/product-modules` (super admin) → `[{ key, label, description, is_installed, is_enabled,
  is_switchable, load_error, updated_at }]` : Sites web en premier (non commutable), puis les modules installés,
  puis les interrupteurs d'un module non installé.
- `PATCH /api/v1/admin/product-modules/{key}` (super admin), corps `{ "is_enabled": true }` → la ligne mise à jour ;
  400 pour `websites`, 404 pour un module non installé.
- `GET /api/v1/notifications/history?module_key=&before=&limit=` → `{ items: [{ id, category, module_key, level,
  title, body, url, read, created_at }], unread_count }` : les notifications du module nommé (`websites` pour celles
  du cœur), toutes sans `module_key` ; `unread_count` compte dans le même périmètre.
  `POST /api/v1/notifications/read-all?module_key=` → 204 : marque lues celles du module nommé, toutes sans.
- `GET /api/v1/notifications/{id}/detail` → `{ notification, module_label, open_url, open_label, cases: [{ key,
  title, subtitle, tag, summary, facts, links, evidence, website_url, open_url, screenshots: { status, items,
  failure }, email: { status, recipient_email, refusal, sent_label } }] }` ; `status` des captures : `none`,
  `pending`, `ready`, `failed` ; `view` d'une capture : `problem` (en premier, avec le libellé du module), `desktop`,
  `mobile` ; `status` du mail : `available`, `unavailable`, `scheduled` (`sent_label` dit quand il partira), `sent`,
  `declined`.
- `POST /api/v1/notifications/{id}/cases/{case_key}/email-draft` → `{ recipient_email, recipient_name, subject, body,
  is_written_by_model, signature_name }` : le mail déjà écrit, sinon un nouveau ; `?rewrite=true` le fait réécrire.
  `POST …/email-draft/stream` (mêmes paramètres) suit l'écriture en `text/event-stream` : `recipient`
  `{ recipient_email, recipient_name, signature_name }`, des `progress` `{ subject, body }` au fil du texte, puis
  `draft` (le mail ci-dessus, tout de suite quand il est déjà écrit) ou `failure` `{ detail }`.
  `PUT …/email-draft`, corps `{ subject, body }` → 204 : garde les retouches (409 si le mail n'a jamais été écrit).
  `POST …/email`, corps `{ subject, body, send_at }` → `{ sent_label }` : `send_at` (UTC sans `Z`, facultatif)
  programme l'envoi ; `PUT …/decline` → 204, et annule un envoi programmé. Un refus du module répond 409 avec sa
  raison en français.
  `DELETE …/scheduled-email` → 204 : annule l'envoi programmé, le cas propose de nouveau son mail tel qu'il a été
  gardé ; 409 si aucun mail n'est programmé, ou s'il part ou est déjà parti.
- `GET /api/v1/notifications/email-send-time` → `{ suggested_send_at, suggested_label, morning_send_at,
  morning_label }` : `suggested_*` est le prochain matin à 9 h (heure de Paris) entre 20 h et 9 h, le dimanche ou un
  jour férié, sinon les deux à `null` ; `morning_*` est toujours le prochain matin à 9 h d'un jour où les mails se
  lisent, et son libellé (« demain à 9 h »).
- Conversations avec l'assistant d'un module, gardées par le cœur (`models/module_assistant_conversation.py`) :
  `GET /api/v1/module-assistant/{module_key}/conversations?q=` → `{ groups: [{ label, conversations: [{ id, title
  }] }] }`, par jour (« Aujourd’hui », « Samedi 5 décembre », « La semaine dernière », « Novembre 2026 »), la plus
  récente d'abord ; `q` cherche dans les questions, les réponses et les lignes qu'elles ont listées, sans compter les
  accents ni les majuscules. `GET …/conversations/{id}` → `{ id, title, exchanges: [{ question, answer }] }` (404
  pour la conversation d'un autre). `POST …/conversations`, corps `{ question, answer }` (la réponse telle que le
  module l'a donnée, ses cartes comprises) → 201 et la conversation ; `POST …/conversations/{id}/exchanges` ajoute un
  échange. 413 quand une réponse ou une conversation est trop lourde.
- `?module_key=` sur `GET /api/v1/campaigns` (liste et `upcoming_sends_7d`), `/campaigns/forecast`,
  `/campaigns/prospect-memberships` et `/campaigns/results/benchmarks` : les campagnes du module nommé, toutes sans.
  Chaque campagne renvoie son `module_key` ; `POST /campaigns` prend le `module_key` du module ouvert.

### Contrats qui changent pour le dashboard

- Lancement / reprise / remplissage d'une campagne (`CampaignEnqueueOutcome`, réponse de `launch` et `resume`) : les
  champs `skipped_no_assistant` et `skipped_no_loyalty_card_demo` disparaissent, remplacés par
  `skipped_without_offer: [{ module_key, module_label, prospects: [{ id, name }] }]`. Le message texte reste
  construit par l'API.
- `GET/PATCH /api/v1/auth/me` et `/users` : plus de `assistant_monthly_price_cents` ni
  `assistant_annual_free_months`. Le prix de la réceptionniste se lit et s'écrit sur
  `GET/PUT /api/v1/ai-assistants/pricing` → `{ monthly_price_cents, annual_free_months }`.
- Modèles SMS (`GET /sms/templates`) : `module` vaut la clé du module vendu (`websites`, `ai-assistant`,
  `apple-wallet`).
- Modèles d'email (`GET /email-templates` et chaque réponse qui renvoie un modèle) : `module` vaut la clé du module
  que le modèle vend, lue dans ses variables comme une campagne la lit (`{lien_assistant}` → `ai-assistant`, aucune
  variable de module → `websites`). Rien n'est stocké : changer le texte d'un modèle peut le changer de module.
- Les routes de la réceptionniste gardent leurs chemins (`/ai-assistants/…`, `/public/{slug}/…`, `/client/{token}/…`).

## Web et demo-host — layers Nuxt

`web/nuxt.config.ts` et `demo-host/nuxt.config.ts` étendent `productModuleLayers('web' | 'demo-host')`
([`product-modules.mjs`](../product-modules.mjs)) : `github:<dépôt>/<app>#<tag>` en prod, le clone local quand
`DLH_PRODUCT_MODULES_DIR` pointe sur le dossier des clones.

Dans un layer, `~/` désigne l'application hôte (le cœur) : les imports vers le cœur restent en `~/…`, les imports
entre fichiers du module passent en **relatif**. Chaque layer déclare ses propres dossiers de composants (mêmes
préfixes que le cœur : `ui/` donne `Ui…`, le reste sans préfixe) et un plugin qui inscrit le module dans les registres
du cœur. Jamais de fichier de layer au même chemin qu'un fichier du cœur : l'un masque l'autre.

L'assistant d'un module se monte avec `UiModuleAssistantChat`, `conversation-key` étant la clé du module : le chat
garde ses conversations par le cœur (liste par jour, recherche, « Nouvelle »), dessine les lignes et le bouton d'une
réponse (`rows`, `rest_label`, `action`), et s'ouvre sur sa dernière question ; au retour par l'historique, il rend
la place laissée, sauf si un échange s'est ajouté entre-temps (la fin d'une série de mails). Le module dessine ses fiches par le slot `card`, et la relecture des mails qu'un outil a
préparés par le slot `email-review` (`emailReview`, `exchangeId`).

Pièces partagées : `UiRecordRow` et `UiRecordRowGroup` (une ligne = un nom et un fait, la même dans toutes les listes),
`UiEmailSendChoice` (« Programmer pour demain à 9 h », puis « Envoyer maintenant »). Le dashboard défile dans le
`<main>` de son layout : le plugin `dashboard-scroll-memory.client.ts` garde la place de chaque page dans l'historique
et la rend au retour ; une page qui place elle-même son défilement le dit par `useDashboardScroll().placeScrollFromPage()`.

Un mail écrit par l'IA se suit avec le composable `useEmailDraft` : écriture en direct, retouches gardées, « Réécrire »,
envoi maintenant ou au matin choisi (`send(sendAt)`). Il prend une `EmailDraftSource` (`types/EmailDraft.ts`) qui dit
où le mail s'écrit, se garde et part : `NotificationsService.caseEmailSource` pour le cas d'une notification, la source
du module pour sa propre page (la fiche d'un site d'Entretien de sites). Le mail d'une notification est gardé sur la
notification, celui de la fiche sur le site : deux brouillons distincts pour le même site.

`DLH_PRODUCT_MODULES_DISABLED=1` construit une application sans aucun layer, le cœur seul : c'est la preuve que le
cœur ne dépend d'aucun fichier de module.

### Ce que le dashboard montre du module ouvert

Un module ne déclare que son menu (`navGroups`, `home`, `primaryCta`, `settingsLinks`) ; le cœur en déduit le reste
(`web/app/utils/moduleNavigation.ts`, `web/app/composables/useModuleNavigation.ts`, `useSettingsNav.ts`).

- **Menu de gauche** : le menu du module, sans le lien vers `/dashboard`, qui est le tableau de bord des Sites web.
  Avec un autre module ouvert, `/dashboard` mène à l'accueil de ce module (middleware `websites-dashboard`). Un
  module qui a son propre tableau de bord le met dans son menu, à sa propre adresse.
- **« Paramètres »** : les pages communes (envoi, santé email, compte, aide, administration) se voient partout. Une
  page du cœur qui porte `requiredModuleFeature` (`web/app/constants/settingsNav.ts`) ne se voit que dans les modules qui s'en
  servent : « Modèles d'email » (`has_email_templates`), « Relance SMS » (`has_sms_templates` ; hors Sites web elle
  s'appelle « Expéditeur SMS » et ne garde que le nom d'expéditeur), « Vidéo de prospection » (le module a une prise
  dans `PresenterVideoAdapterRegistry`). Une page inscrite par un module (`SettingsNavRegistry.register`) ne se voit
  que dans ce module. La page ouverte garde toujours son lien, quel que soit le module.
- **Pages filtrées** : « Modèles d'email » liste les modèles du module ouvert, « Vidéo de prospection » sa prise.
  Ouvertes par leur adresse dans un module qui ne s'en sert pas, elles montrent tout.
- **« Suivi des emails » et « Suivi des SMS »** : la liste, les chiffres et les réponses à traiter sont ceux du
  module ouvert (`?module_key=` sur `/emails/logs`, `/emails/stats`, `/emails/replies/pending`, `/sms/messages`,
  `/sms/stats`, `/sms/replies/pending`). Chaque envoi est rangé sous un module à sa création
  (`email_logs.module_key`, `sms_messages.module_key`), sans que le module ait à le dire : le cœur note quel module
  travaille à chaque entrée dans son code (`ModuleAtWork` : ses routes, ses boucles, ses événements Stripe, les
  balises de ses démos, et l'envoi d'un mail qu'il a préparé : depuis la page d'une notification ou à l'heure
  programmée). Un email de campagne prend le module de sa campagne, une réponse celui de l'email
  d'origine, un email écrit à la main celui du module ouvert dans le dashboard. Un SMS prend le module de son
  modèle ; écrit à la main, celui dont il porte les liens (`owns_sms_message`), sinon celui du module ouvert. Le
  reste va aux Sites web. Un message laissé sur un site démo n'apparaît dans les réponses à traiter que dans les
  Sites web. Hors Sites web, le bouton des réglages de « Suivi des SMS » s'appelle « Expéditeur SMS ».
- **Notifications** : la liste (page « Notifications » et historique des paramètres), son « Tout marquer lu » et le
  compteur de la barre du bas sont ceux du module ouvert (`?module_key=` sur `/notifications/history` et
  `/notifications/read-all`). Chaque notification est rangée sous un module à sa création
  (`notifications.module_key`, `websites` pour celles du cœur) : un événement de module prend le module nommé, sinon
  le module au travail, sinon celui dont la clé est la catégorie ou dont l'étiquette ouvre le texte
  (`notification_tag`) ; une visite de sa page et un SMS prennent leur module ; un email, celui de son journal
  (`email_logs.module_key`), un envoi programmé en échec celui de son module ou de sa notification, sinon
  (désabonnement, réponse programmée en échec) celui du dernier email envoyé à cette adresse, et son texte porte
  alors l'étiquette du module, comme un SMS. Ouvrir une notification
  (depuis la liste ou un push) passe le menu sur son module. Les notifications d'avant la colonne sont rangées par
  leur catégorie ou leur étiquette ; celles des emails restent aux Sites web.
- **Création de campagne** (volet « Nouvelle campagne ») : les modèles d'email et de SMS proposés sont ceux du
  module ouvert ; un module sans modèles à lui les voit tous. Le tunnel d'automatisation, qui crée des sites démo, ne
  propose que les modèles des Sites web.
- **Campagnes** : la liste, ses « Prochains envois · 7 j », le prévisionnel, la recherche de la palette, le choix
  « Ajouter à une campagne », les badges du volet « Ajouter des prospects » et les comparaisons de l'onglet
  « Résultats » ne montrent que les campagnes du module ouvert ; les « campagnes actives » de l'accueil des Sites web
  ne comptent que les siennes. Le module d'une campagne se lit à chaque requête dans
  ses messages, comme le moteur le lit pour le verrou entre modules (`api/services/campaign_module_service.py`) : celui
  dont ses modèles d'email vendent l'offre, ou celui de son premier SMS. La campagne « Relances SMS J+30 » et les SMS
  automatiques sont aux Sites web. Une campagne dont aucun message n'est encore choisi reste au module ouvert à sa
  création (`campaigns.created_from_module_key`). Ouvrir une campagne passe le menu sur son module.
- **Volet d'un prospect** : un bloc inscrit par un module (`ProspectDrawerExtensionRegistry.registerSection`) ne se
  voit que dans ce module, et son `isShown` décide alors ; le bouton principal du pied est celui du module ouvert
  (`registerPrimaryAction`), aucun bouton principal pour un module qui n'en inscrit pas. « Vendu », le bouton du site
  démo et « Comportement démo » sont réservés aux Sites web.
- **« Mes prospects »** : « Générer les sites » dans la barre de sélection n'apparaît que dans les Sites web
  (`canBulkGenerateSites` des options de liste, faux quand un module ne le dit pas).
- **Carte de prospection** : la carte compte tous les prospects, communs aux modules ; le volet d'une zone ne compte
  que les emails du module ouvert (`?module_key=` sur `/dashboard/coverage/prospects`), et « Démo » et « Vendu » ne
  s'y voient que dans les Sites web.
- **Messages en bas d'écran** : « Lead à valider » (recherche de prospects) ne s'affiche que dans un module dont le
  menu a « Mes prospects », et la fin d'une automatisation que dans un module dont le menu a « Automatisations ».
- **Palette Ctrl+K** : les pages listées sont celles du module ouvert (son menu, son bouton principal, ses réglages,
  puis les pages de « Paramètres » qu'il voit). Une action ou une recherche liée à une page (« Créer un site »,
  « Nouvelle campagne », recherche de prospects ou de campagnes) n'apparaît que si le module a cette page. Un module y
  ajoute la recherche de ses propres fiches (`CommandPaletteSearchRegistry.register`), interrogée seulement quand il
  est ouvert ; sa route trouve un numéro de téléphone écrit de n'importe quelle façon avec `PhoneNumberSearch` du cœur
  (`api/services/phone_number_search.py`).
- **Barre du bas** (application installée) : au centre le `primaryCta` du module (aucun bouton sans `primaryCta`) ;
  autour, les pages du module (les liens de son menu sous `home`), puis « Notifications », puis les pages communes
  de prospection que son menu contient (Campagnes, Suivi des emails, Suivi des SMS, Mes prospects). Quatre onglets
  sur téléphone, six sur iPad, avec les compteurs du menu. Seule la barre des Sites web est écrite à la main
  (`web/app/constants/mobileTabBar.ts`).

## Déploiement

- **API (VPS)** : `api/scripts/product_module_requirements.py` écrit les lignes `pip`
  (`<paquet> @ git+https://github.com/<dépôt>@<tag>#subdirectory=api`) ; le VPS les installe après
  `api/requirements.txt`, avec `--force-reinstall --no-deps` (pip compare les versions, pas les tags). Les
  dépendances qu'un module déclare ne sont donc pas installées en prod : chacune doit aussi figurer dans
  `api/requirements.txt` du cœur (ex. `h2` pour les notifications APNs du Wallet). Les migrations du module passent
  avec celles du cœur (`schema_migrations`, par nom), après le `create_all` qui crée déjà ses tables.
- Côté npm, même règle : le `package.json` de l'application déclare ce que ses layers importent (`@dicebear/*` pour
  les démos de la réceptionniste, `qrcode` pour le Wallet) ; un layer `github:` n'installe pas ses dépendances.
- **Dashboard (OVH) et démos (Vercel)** : `nuxt prepare` et le build récupèrent les layers par giget, avec
  `GIGET_AUTH` (même jeton que pour les templates). `demo-host/vercel.json` redéploie aussi quand
  `product-modules.*` change.
- **Application PC** : le workflow installe les modules avant PyInstaller ; `build_scraper_sidecar.py` embarque les
  paquets de modules installés (leurs routes de sidecar, comme la vidéo de la réceptionniste).
- Les workflows manuels de la réceptionniste (`gen-demo-assistant`, `prod-receptionist-for-business`,
  `dump-receptionist-targets`) restent dans le cœur, avec les secrets du VPS ; ils importent le paquet du module.

## Module privé

Un module dont le dépôt est privé porte `"private": true` dans `product-modules.json`, comme `missions`.
GitHub ne donne pas ce dépôt anonymement, donc :

- `product_module_requirements.py` et `productModuleLayers()` le laissent de côté (avec un avertissement), sauf clone
  local dans `DLH_PRODUCT_MODULES_DIR` : le cœur se construit et se teste sans lui, sur n'importe quelle machine.
- Les workflows le récupèrent avec **sa clé de déploiement en lecture seule** : secret `MISSIONS_MODULE_DEPLOY_KEY`
  du cœur, clé publique dans les *Deploy keys* du dépôt du module. `deploy-api.yml` en fait une roue (`pip wheel`)
  envoyée au VPS avec `api/`, si bien que le serveur ne détient aucune clé ; `deploy-web.yml` et
  `desktop-release.yml` le clonent dans `web/.private-modules/`, où ses imports se résolvent sur `web/node_modules`.
- Sans le secret, les déploiements passent **sans le module** (avertissement dans le journal du workflow).
- Prérequis de l'organisation GitHub : *Settings → Member privileges → Deploy keys → Enabled*.
- Un autre module privé suit le même schéma : un secret `<MODULE>_MODULE_DEPLOY_KEY` et les mêmes étapes dans les
  trois workflows.

## Publier une version d'un module

1. Taguer `main` du dépôt du module (`vX.Y.Z`) et pousser le tag.
2. Passer `ref` à `vX.Y.Z` dans `product-modules.json` du cœur : le push sur `main` redéploie l'API, le dashboard,
   les démos et l'application PC (hors créneau d'envoi 8 h-14 h, comme tout déploiement de l'API).

## Développer un module en local

```bash
# Le clone à côté du cœur, puis, dans le venv de api/ du cœur :
git clone git@github.com:DevLeadHunter/devleadhunter-module-receptionist.git ../devleadhunter-module-receptionist
pip install -e ../devleadhunter-module-receptionist/api
```

```bash
# web/ et demo-host/ étendent les clones locaux : chemin ABSOLU du dossier qui contient les clones
# (résolu depuis web/ ou demo-host/, un chemin relatif tomberait à côté).
export DLH_PRODUCT_MODULES_DIR=/chemin/vers/Projects
```

Un layer cloné n'a pas de `node_modules` : `vue`, `@dicebear/*`… se résolvent par une jonction
`<module>/web/node_modules` vers `web/node_modules` du cœur (idem pour `demo-host/`), ignorée par git. Sous Windows,
`mklink /J`, et la retirer avec `cmd /c rmdir`, jamais `rm -rf` (qui viderait le dossier du cœur).

Les tests d'un module tournent depuis `api/` du cœur, sur ses fixtures :
`python -m pytest ../../devleadhunter-module-receptionist/api/tests`.
