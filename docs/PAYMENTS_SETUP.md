# NEXUS - configuration des paiements

## État actuel

- Le catalogue contient les 18 marchés retenus : 11 pour MTN MoMo et 10 pour Orange Money.
- Les tarifs actuels sont définis uniquement en XAF/XOF, en reprenant les montants FCFA déjà présents dans NEXUS. Aucun taux de change ni tarif local n'est inventé pour les autres devises.
- Le connecteur MTN Collections (Request to Pay + consultation authentifiée du statut) est codé. Il utilise la nouvelle plateforme MTN One API : https://momoapi.momo.africa.
- Nigeria (NG) et Soudan du Sud (SS) restent bloqués dans le code tant que MTN n'a pas confirmé la fin de leur migration.
- Orange Money reste désactivé : l'API Web Payment/M Payment est réservée aux marchands Orange Money approuvés et nécessite l'accès au contrat technique et aux identifiants délivrés au marchand.
- Aucun paiement réel n'est activé par défaut.

## Devises et tarifs

Les marchés XAF/XOF réutilisent les prix des forfaits NEXUS déjà définis. Les autres marchés renvoient amount=null et price_status=local_price_required. Le paiement est refusé tant qu'un tarif local approuvé n'est pas configuré.

Routes :
- GET /payments/markets : marchés, devises et opérateurs prévus.
- POST /payments/quote avec country_code et plan_code : prix local disponible.

## MTN MoMo

Le connecteur attend des identifiants distincts par pays, stockés uniquement dans les variables d'environnement du serveur :

- NEXUS_MTN_MOMO_ENABLED : interrupteur technique, à laisser absent ou false par défaut.
- NEXUS_MTN_MOMO_LIVE_APPROVED : seconde barrière obligatoire, à laisser absent ou false tant que la mise en production n'a pas été explicitement approuvée.
- MTN_MOMO_CM_USER_ID, MTN_MOMO_CM_CREDENTIAL_TOKEN, MTN_MOMO_CM_SUBSCRIPTION_KEY (même structure pour chaque code pays MTN).

Codes pays : CM, NG, GH, ZA, BJ, CI, CG, RW, ZM, SS, LR.

La plateforme MTN One API utilise le nouvel identifiant marchand, le Credential Token, l'en-tête obligatoire X-Target-Environment et l'hôte momoapi.momo.africa. Les secrets ne doivent jamais être ajoutés au dépôt Git.

Le code actuel vise l'hôte de production. Ne définis jamais NEXUS_MTN_MOMO_ENABLED=true ni NEXUS_MTN_MOMO_LIVE_APPROVED=true avant d'avoir reçu les accès marchands de MTN, réalisé une validation sandbox séparée, obtenu l'autorisation de mise en production et confirmé chaque marché avec l'opérateur. Le connecteur de cette branche pointe vers l'hôte de production et n'est pas un environnement sandbox.

Lorsqu'une demande MTN est acceptée, elle reste pending. Le moniteur consulte le statut authentifié toutes les 30 secondes. Le forfait n'est marqué payé qu'après confirmation SUCCESSFUL et concordance de la référence, du montant et de la devise. La mise à jour est idempotente. Si la clé WireGuard du compte n'est pas encore liée, le paiement peut être payé mais le compte reste inactif jusqu'à l'association de la clé.

Le numéro payeur est envoyé à MTN. Le numéro destinataire n'est pas un champ libre de Request to Pay : le compte marchand bénéficiaire est déterminé par les identifiants marchands MTN du pays. NEXUS ne doit donc pas permettre au client de remplacer le bénéficiaire par un numéro quelconque.

## Orange Money

L'intégration Web Payment/M Payment n'est pas codée à partir de suppositions. Il faut d'abord :
1. obtenir le statut de marchand Orange Money et l'approbation KYA dans le pays concerné ;
2. recevoir la documentation technique et les identifiants du produit Web Payment/M Payment ;
3. valider le parcours OTP et les notifications/statuts auprès d'Orange ;
4. seulement ensuite développer et tester le connecteur par pays.

Le bénéficiaire est le compte marchand Orange configuré avec l'opérateur, pas un numéro libre fourni à chaque achat.

## Routes de paiement et sécurité

- POST /admin/payments reste protégée par le jeton administrateur.
- POST /admin/payments/{reference}/sync permet une synchronisation manuelle MTN.
- Le moniteur serveur effectue aussi la synchronisation MTN automatique toutes les 30 secondes.
- Les callbacks non authentifiés ne déclenchent jamais l'activation.
- Le backend expose maintenant `POST /client/payments` et `GET /client/payments/{reference}`, protégés par le jeton client Bearer. Le compte destinataire est déduit du numéro enregistré dans la demande client liée ; un numéro destinataire arbitraire est refusé.
- Le montant est recalculé côté serveur à partir du pays et du forfait : l'application ne peut pas imposer son propre montant.
- Le checkout client est verrouillé par `NEXUS_CLIENT_PAYMENTS_ENABLED`, absent ou `false` par défaut. Ne le passer à `true` qu'après déploiement HTTPS, raccordement Android et validation des contrôles opérateur. Ne jamais exposer le jeton administrateur dans l'application.

## Conditions avant production

Les paiements restent désactivés tant que les tarifs locaux, comptes marchands, secrets, autorisations opérateur, tests sandbox, domaine serveur HTTPS et parcours client authentifié ne sont pas validés. Ne pas utiliser de véritables numéros clients pour des essais.
